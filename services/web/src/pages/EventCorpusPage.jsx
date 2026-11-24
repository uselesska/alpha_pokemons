import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import './EventCorpusPage.css'

const STATUS = {
  pending: 'В очереди',
  running: 'Обрабатываются',
  retryable_failure: 'Ожидают повтора',
  completed: 'С событиями',
  insufficient: 'Без подтверждённых событий',
  skipped: 'Пропущены фильтром',
  quarantined: 'Некорректный вход',
  failed: 'Техническая ошибка',
  needs_review: 'Требуют проверки',
}

function Event({ event }) {
  return (
    <article className="corpus-event">
      <h3>{event.subject}</h3>
      {event.event_date && <small>{event.event_date}</small>}
      {event.evidence && <blockquote>{event.evidence}</blockquote>}
      <ul className="corpus-sources">
        {event.sources.filter((url) => /^https?:\/\//i.test(url)).map((url, index) => (
          <li key={url}><a href={url} target="_blank" rel="noreferrer">Источник {index + 1}</a></li>
        ))}
      </ul>
    </article>
  )
}

export default function EventCorpusPage({ user, onSessionExpired }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(false)
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function refresh() {
      try {
        const result = await api.eventCorpus(user.token, { signal: controller.signal })
        if (controller.signal.aborted) return
        setData(result)
        setError(false)
      } catch (failure) {
        if (controller.signal.aborted) return
        if (failure.status === 401) {
          expire()
          return
        }
        setError(true)
      }
      timer = setTimeout(refresh, 10000)
    }
    refresh()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [user.token])

  const matching = data?.matching
  const events = data?.events ?? []
  const eventsById = new Map(events.map((event) => [event.id, event]))
  const comparisons = Object.values(matching?.counts ?? {}).reduce((sum, count) => sum + count, 0)

  return (
    <section className="corpus-page">
      <h1>Корпус событий</h1>
      {error && <p role="alert">Не удалось обновить состояние корпуса.</p>}
      {!data && !error && <p role="status">Загружаем корпус…</p>}
      {data && !data.batch && <p>Пока нет запущенных прогонов.</p>}
      {data?.batch && (
        <>
          <dl className="corpus-metrics" aria-label="Результаты прогона">
            <div><dt>Публикации</dt><dd>{data.publications}</dd></div>
            <div><dt>Извлечённые события</dt><dd>{events.length}</dd></div>
            <div><dt>Проверенные пары</dt><dd>{matching ? comparisons : '—'}</dd></div>
            <div><dt>Пары в LLM</dt><dd>{matching?.llm_pairs ?? '—'}</dd></div>
            <div><dt>Предложенные группы</dt><dd>{matching?.groups.length ?? '—'}</dd></div>
          </dl>
          <ul className="corpus-statuses">
            {Object.entries(data.statuses).map(([status, count]) => (
              <li key={status}>{STATUS[status] ?? status} · {count}</li>
            ))}
          </ul>
          <h2>Сопоставление</h2>
          {!matching && <p>Результат появится после завершения извлечения и проверки пар.</p>}
          {matching && !matching.batch.matching_complete && <p>Сопоставление завершено частично.</p>}
          {matching?.batch.matching_complete && !matching.groups.length && <p>Групп для объединения нет.</p>}
          {matching?.groups.map((group, index) => (
            <details className="corpus-group" key={group.group_id}>
              <summary>Группа {index + 1} · {group.members.length} событий</summary>
              {group.members.map(({ event_id }) => {
                const event = eventsById.get(event_id)
                return event ? <Event key={event_id} event={event} /> : <p key={event_id}>{event_id}</p>
              })}
            </details>
          ))}
          <h2>Извлечённые события</h2>
          <div className="corpus-events">
            {events.map((event) => <Event key={event.id} event={event} />)}
          </div>
        </>
      )}
    </section>
  )
}
