import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { api } from '../shared/api/client.js'

export default function FeedPreparation({ user, onChange }) {
  if (user.accessRole !== 'company_user') return null
  return <CompanyFeedPreparation key={user.token} token={user.token} onChange={onChange} />
}

function CompanyFeedPreparation({ token, onChange }) {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [statusError, setStatusError] = useState('')
  const [sending, setSending] = useState(false)
  const [requestState, setRequestState] = useState(null)
  const session = useRef(null)
  const notifyChange = useEffectEvent(() => onChange?.())
  useEffect(() => {
    const controller = new AbortController()
    session.current = controller.signal
    let timer
    let last = null
    const poll = async () => {
      try {
        const data = await api.publicationStatus(token, { signal: controller.signal })
        if (controller.signal.aborted) return
        const fingerprint = `${data.published_events}:${data.processing}:${data.last_completed}:${data.last_failed}`
        if (last !== null && last !== fingerprint) notifyChange()
        last = fingerprint
        setStatus(data)
        setStatusError('')
      } catch {
        if (!controller.signal.aborted) setStatusError('Не удалось обновить статус подготовки.')
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, 5000)
      }
    }
    void poll()
    api.refreshFeed(token, false, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setRequestState(data.state)
    }).catch(() => {
      if (!controller.signal.aborted) setError('Не удалось запустить подбор новостей. Попробуйте ещё раз.')
    })
    return () => { controller.abort(); clearTimeout(timer); session.current = null }
  }, [token])
  const refresh = async () => {
    const signal = session.current
    setSending(true); setError('')
    try {
      const result = await api.refreshFeed(token, true, { signal })
      if (signal?.aborted) return
      setRequestState(result.state)
      if (result.state === 'llm_not_configured') setError('Анализ новых публикаций недоступен: не настроен доступ к LLM (LLM_BASE_URL, LLM_API_KEY).')
      else if (result.state === 'budget_limit') setError('Лимит новых анализов исчерпан. Готовые карточки доступны.')
      else if (result.state === 'no_candidates') setError('Новых подходящих публикаций для анализа пока нет.')
    } catch { if (!signal?.aborted) setError('Не удалось обновить подбор. Повторите позже.') }
    finally { if (!signal?.aborted) setSending(false) }
  }
  const message = status?.processing ? `Готовим разбор для вашей компании и роли. В очереди и обработке: ${status.processing}. Карточки появятся автоматически.`
    : status?.last_paused ? 'Подготовка приостановлена для сохранения лимита. Готовые карточки доступны.'
    : status?.last_failed ? 'Часть обработки завершилась технической ошибкой. Это не означает отсутствие влияния новости.'
    : status?.last_completed && !status?.published_events ? 'Новости проверены, но подтверждённых выводов для этой компании и роли пока недостаточно.'
    : status?.llm_configured === false || requestState === 'llm_not_configured' ? 'Анализ новых публикаций недоступен: не настроен доступ к LLM. Готовые карточки и чат по ним работают.'
    : status?.budget_remaining_requests === 0 || requestState === 'budget_limit' ? 'Лимит новых анализов исчерпан. Сохранённые результаты доступны.'
    : status?.published_events ? `Готовых карточек: ${status.published_events}. Новые публикации проверяются для вашей компании и роли.`
    : requestState === 'no_candidates' ? 'Подходящих публикаций для анализа пока нет. Новые новости поступают автоматически.'
    : 'Подбираем публикации для вашей компании и роли…'
  return <section className="feed-preparation" aria-live="polite">
    <p>{message}</p>
    {error && <p role="alert">{error}</p>}
    {statusError && <p role="alert">{statusError}</p>}
    <button type="button" className="pill" onClick={refresh} disabled={sending || status?.processing > 0}>{sending ? 'Обновляем…' : 'Проверить новые новости'}</button>
  </section>
}
