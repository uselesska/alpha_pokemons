import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'

export default function FeedPreparation({ user, onChange }) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [statusError, setStatusError] = useState(false)
  const [sending, setSending] = useState(false)
  const [requestState, setRequestState] = useState(null)
  const notify = useEffectEvent(() => onChange?.())
  useEffect(() => {
    if (user.accessRole !== 'company_user') return
    const controller = new AbortController()
    let last = null
    const poll = () => api.publicationStatus(user.token, { signal: controller.signal }).then((data) => {
      if (controller.signal.aborted) return
      const fingerprint = `${data.published_events}:${data.processing}:${data.last_completed}:${data.last_failed}`
      if (last !== null && last !== fingerprint) notify()
      last = fingerprint
      setStatus(data)
      setStatusError(false)
    }).catch(() => {
      if (!controller.signal.aborted) setStatusError(true)
    })
    api.refreshFeed(user.token, false, { signal: controller.signal }).then((data) => { setRequestState(data.state); return poll() }).catch((err) => { if (err.name !== 'AbortError') setError('Не удалось запустить подбор новостей. Попробуйте ещё раз.') })
    const timer = setInterval(poll, 5000)
    return () => { controller.abort(); clearInterval(timer) }
  }, [user.token, user.accessRole])
  if (user.accessRole !== 'company_user') return null
  const refresh = async () => {
    setSending(true); setError('')
    try {
      const result = await api.refreshFeed(user.token, true)
      setRequestState(result.state)
      if (result.state === 'llm_not_configured') setError('Анализ новых публикаций недоступен: не настроен доступ к LLM (LLM_BASE_URL, LLM_API_KEY).')
      else if (result.state === 'budget_limit') setError('Лимит новых анализов исчерпан. Готовые карточки доступны.')
      else if (result.state === 'no_candidates') setError('Новых подходящих публикаций для анализа пока нет.')
      try {
        setStatus(await api.publicationStatus(user.token))
        setStatusError(false)
      } catch {
        setStatusError(true)
      }
      onChange?.()
    } catch { setError('Не удалось обновить подбор. Повторите позже.') }
    finally { setSending(false) }
  }
  const message = status?.processing ? `Готовим разбор для вашей компании и роли. В очереди и обработке: ${status.processing}. Карточки появятся автоматически.`
    : status?.last_paused ? 'Подготовка приостановлена для сохранения лимита. Готовые карточки доступны.'
    : status?.last_failed ? 'Часть обработки завершилась технической ошибкой. Это не означает отсутствие влияния новости.'
    : status?.last_completed && !status?.published_events ? 'Новости проверены, но подтверждённых выводов для этой компании и роли пока недостаточно.'
    : status?.published_events ? `Готовых карточек: ${status.published_events}. Новые публикации проверяются для вашей компании и роли.`
    : status?.llm_configured === false || requestState === 'llm_not_configured' ? 'Анализ новых публикаций недоступен: не настроен доступ к LLM. Готовые карточки и чат по ним работают.'
    : status?.budget_remaining_requests === 0 || requestState === 'budget_limit' ? 'Лимит новых анализов исчерпан. Сохранённые результаты доступны.'
    : requestState === 'no_candidates' ? 'Подходящих публикаций для анализа пока нет. Новые новости поступают автоматически.'
    : 'Подбираем публикации для вашей компании и роли…'
  return <section className="feed-preparation" aria-live="polite">
    <div className="feed-preparation__status">
      <p>{message}</p>
      {error && <p role="alert">{error}</p>}
      {statusError && <p role="alert">Не удалось обновить статус подготовки.</p>}
    </div>
    <button type="button" className="btn btn--dark feed-preparation__action" onClick={refresh} disabled={sending || status?.processing > 0}>{sending ? 'Обновляем…' : 'Проверить новые новости'}</button>
  </section>
}
