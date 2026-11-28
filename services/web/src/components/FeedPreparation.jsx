import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { api } from '../shared/api/client.js'

export default function FeedPreparation({ user, onChange, onStatus, groupFeed }) {
  if (user.accessRole === 'group_user' && groupFeed) {
    const busy = groupFeed.status === 'loading' || groupFeed.refreshing
    const message = busy ? 'Обновляем ленту выбранной компании…'
      : groupFeed.status === 'error' ? 'Не удалось загрузить ленту выбранной компании.'
      : `Готовых карточек: ${groupFeed.total}. Лента выбранной компании и роли.`
    return <PreparationPanel message={message} onRefresh={onChange} busy={busy} label="Обновить ленту" />
  }
  if (user.accessRole !== 'company_user') return null

  return (
    <CompanyFeedPreparation
      key={user.token}
      token={user.token}
      onChange={onChange}
      onStatus={onStatus}
    />
  )
}

function CompanyFeedPreparation({ token, onChange, onStatus }) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [statusError, setStatusError] = useState(false)
  const [sending, setSending] = useState(false)
  const [requestState, setRequestState] = useState(null)
  const session = useRef(null)

  const reportStatus = useEffectEvent((data, changed) => {
    setStatus(data)
    setStatusError(false)
    onStatus?.(data)
    if (changed) onChange?.()
  })

  useEffect(() => {
    const controller = new AbortController()
    let last = null
    let timer
    let statusRequest

    const poll = async (manual = false) => {
      clearTimeout(timer)
      statusRequest?.abort()
      const request = new AbortController()
      statusRequest = request

      try {
        const data = await api.publicationStatus(token, { signal: request.signal })
        if (request.signal.aborted) return

        const fingerprint = `${data.published_events}:${data.processing}:${data.last_completed}:${data.last_failed}`
        const changed = last !== null && last !== fingerprint
        last = fingerprint
        reportStatus(data, manual || changed)
      } catch {
        if (!request.signal.aborted) setStatusError(true)
      } finally {
        if (!request.signal.aborted) timer = setTimeout(poll, 5000)
      }
    }

    session.current = { poll, signal: controller.signal }
    void poll()

    api.refreshFeed(token, false, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setRequestState(data.state)
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Не удалось запустить подбор новостей. Попробуйте ещё раз.')
        }
      })

    return () => {
      controller.abort()
      statusRequest?.abort()
      clearTimeout(timer)
      session.current = null
    }
  }, [token])

  const refresh = async () => {
    const activeSession = session.current
    if (!activeSession) return
    const { poll, signal } = activeSession

    setSending(true)
    setError('')

    try {
      const result = await api.refreshFeed(token, true, { signal })
      if (signal.aborted) return

      setRequestState(result.state)
      if (result.state === 'llm_not_configured') {
        setError('Анализ новых публикаций недоступен: не настроен доступ к LLM (LLM_BASE_URL, LLM_API_KEY).')
      } else if (result.state === 'budget_limit') {
        setError('Лимит новых анализов исчерпан. Готовые карточки доступны.')
      } else if (result.state === 'no_candidates') {
        setError('Новых подходящих публикаций для анализа пока нет.')
      }

      await poll(true)
    } catch {
      if (!signal.aborted) setError('Не удалось обновить подбор. Повторите позже.')
    } finally {
      if (!signal.aborted) setSending(false)
    }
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

  return (
    <PreparationPanel
      message={message}
      error={error}
      statusError={statusError}
      onRefresh={refresh}
      busy={sending}
      disabled={status?.processing > 0}
      label="Проверить новые новости"
    />
  )
}

function PreparationPanel({ message, error, statusError, onRefresh, busy, disabled, label }) {
  return (
    <section className="feed-preparation" aria-live="polite">
      <div className="feed-preparation__status">
        <p>{message}</p>
        {error && <p role="alert">{error}</p>}
        {statusError && <p role="alert">Не удалось обновить статус подготовки.</p>}
      </div>
      <button
        type="button"
        className="btn btn--dark feed-preparation__action"
        onClick={onRefresh}
        disabled={busy || disabled}
      >
        {busy ? 'Обновляем…' : label}
      </button>
    </section>
  )
}
