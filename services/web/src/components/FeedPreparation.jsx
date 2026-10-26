import { useEffect, useRef, useState } from 'react'
import { api } from '../shared/api/client.js'

export default function FeedPreparation({ user, onChange }) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [requestState, setRequestState] = useState(null)
  const last = useRef(null)
  const changed = useRef(onChange)
  changed.current = onChange
  useEffect(() => {
    if (user.accessRole !== 'company_user') return
    const controller = new AbortController()
    last.current = null
    const poll = () => api.publicationStatus(user.token, { signal: controller.signal }).then((data) => {
      const fingerprint = `${data.published_events}:${data.processing}:${data.last_completed}:${data.last_failed}`
      if (last.current !== null && last.current !== fingerprint) changed.current?.()
      last.current = fingerprint
      setStatus(data)
    }).catch((err) => { if (err.name !== 'AbortError') setError('Не удалось обновить статус подготовки.') })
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
      setStatus(await api.publicationStatus(user.token))
      changed.current?.()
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
    <p>{message}</p>
    {error && <p role="alert">{error}</p>}
    <button type="button" className="pill" onClick={refresh} disabled={sending || status?.processing > 0}>{sending ? 'Обновляем…' : 'Проверить новые новости'}</button>
  </section>
}
