import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import './InsightFeedback.css'

// Причины «не полезно» — по ним бэк считает метрики качества (критерий 8): персонализация, точность, глубина.
const REASONS = [
  { id: 'not_relevant', label: 'Не про нашу компанию' },
  { id: 'inaccurate', label: 'Ошибка в фактах или цифрах' },
  { id: 'obvious', label: 'Очевидно, пересказ новости' },
  { id: 'no_action', label: 'Непонятно, что делать' },
  { id: 'other', label: 'Другое' },
]
const REASON_LABEL = Object.fromEntries(REASONS.map((r) => [r.id, r.label]))
const MAX_COMMENT = 1000

// Своя оценка карточки: 404 feedback_not_found — пользователь ещё не оценивал, это не ошибка.
function useFeedback(user, insightId, onSessionExpired) {
  const [state, setState] = useState({ status: 'loading', saved: null })
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const ctrl = new AbortController()
    api.feedback(user.token, insightId, { signal: ctrl.signal })
      .then((saved) => setState({ status: 'ready', saved }))
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 401) {
          expire()
          return
        }
        setState({ status: err.code === 'feedback_not_found' ? 'ready' : 'error', saved: null })
      })
    return () => ctrl.abort()
  }, [user.token, insightId])

  return [state, setState]
}

export default function InsightFeedback({ user, insightId, onSessionExpired }) {
  const [{ status, saved }, setState] = useFeedback(user, insightId, onSessionExpired)
  const [form, setForm] = useState(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)

  const run = async (action) => {
    setPending(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      if (err.status === 401) {
        onSessionExpired()
        return
      }
      setError(`Оценка не сохранилась: ${err.message}`)
    } finally {
      setPending(false)
    }
  }

  const save = (body) => run(async () => {
    const result = await api.saveFeedback(user.token, insightId, body)
    setState({ status: 'ready', saved: result })
    setForm(null)
  })

  const remove = () => run(async () => {
    await api.deleteFeedback(user.token, insightId)
    setState({ status: 'ready', saved: null })
    setForm(null)
  })

  const openForm = () => setForm({
    reasons: saved?.rating === 'not_useful' ? saved.reasons : [],
    comment: saved?.comment ?? '',
  })

  const toggleReason = (id) => setForm((f) => ({
    ...f,
    reasons: f.reasons.includes(id) ? f.reasons.filter((r) => r !== id) : [...f.reasons, id],
  }))

  const submitForm = (e) => {
    e.preventDefault()
    save({ rating: 'not_useful', reasons: form.reasons, comment: form.comment.trim() || null })
  }

  if (status === 'loading') return null

  // Пока открыта форма «не полезно», подсвечиваем её кнопку, даже если сохранено «полезно».
  const rating = form ? 'not_useful' : saved?.rating

  return (
    <section className="feedback" aria-labelledby="feedback-title">
      <div className="feedback__row">
        <h2 id="feedback-title" className="feedback__title">Карточка была полезна?</h2>
        <div className="feedback__choice">
          <button
            type="button"
            className={`btn btn--soft${rating === 'useful' ? ' feedback__btn--on' : ''}`}
            aria-pressed={rating === 'useful'}
            disabled={pending}
            onClick={() => save({ rating: 'useful' })}
          >
            Полезно
          </button>
          <button
            type="button"
            className={`btn btn--soft${rating === 'not_useful' ? ' feedback__btn--on' : ''}`}
            aria-pressed={rating === 'not_useful'}
            disabled={pending}
            onClick={openForm}
          >
            Не полезно
          </button>
        </div>
      </div>

      {form ? (
        <form className="feedback__form" onSubmit={submitForm}>
          <p className="feedback__hint">Что не так? Можно выбрать несколько.</p>
          <div className="feedback__reasons">
            {REASONS.map((r) => (
              <button
                key={r.id}
                type="button"
                className={`btn btn--small feedback__reason${form.reasons.includes(r.id) ? ' feedback__reason--on' : ''}`}
                aria-pressed={form.reasons.includes(r.id)}
                onClick={() => toggleReason(r.id)}
              >
                {r.label}
              </button>
            ))}
          </div>
          <textarea
            className="feedback__comment"
            rows={3}
            maxLength={MAX_COMMENT}
            placeholder="Комментарий для аналитиков, по желанию"
            value={form.comment}
            onChange={(e) => setForm((f) => ({ ...f, comment: e.target.value }))}
          />
          <div className="feedback__actions">
            <button type="submit" className="btn btn--primary btn--small" disabled={pending}>Отправить отзыв</button>
            <button type="button" className="btn btn--soft btn--small" disabled={pending} onClick={() => setForm(null)}>
              Отмена
            </button>
          </div>
        </form>
      ) : saved && (
        <div className="feedback__saved">
          <p className="feedback__thanks">
            {rating === 'useful'
              ? 'Спасибо, учтём: такие события будем показывать чаще.'
              : 'Спасибо, отзыв поможет точнее отбирать и объяснять события.'}
          </p>
          {rating === 'not_useful' && saved.reasons.length > 0 && (
            <p className="feedback__summary">{saved.reasons.map((r) => REASON_LABEL[r] ?? r).join(', ')}</p>
          )}
          {saved.comment && <p className="feedback__summary">«{saved.comment}»</p>}
          <button type="button" className="feedback__link" disabled={pending} onClick={remove}>Снять оценку</button>
        </div>
      )}

      {status === 'error' && !error && (
        <p className="feedback__error">Не удалось загрузить вашу оценку — можно оценить заново.</p>
      )}
      {error && <p className="feedback__error" role="alert">{error}</p>}
    </section>
  )
}
