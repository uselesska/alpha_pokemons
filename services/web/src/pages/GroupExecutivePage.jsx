import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import './GroupExecutivePage.css'

const roles = { ceo: 'Генеральный директор', cfo: 'Финансовый директор', owner: 'Собственник', chief_accountant: 'Главный бухгалтер', treasurer: 'Казначей' }

function topicsFor(cards) {
  const topics = new Map()
  for (const card of cards) {
    if (!topics.has(card.publication)) topics.set(card.publication, { title: card.event_title, byCompany: new Map() })
    const topic = topics.get(card.publication)
    if (!topic.byCompany.has(card.company_id)) topic.byCompany.set(card.company_id, [])
    topic.byCompany.get(card.company_id).push(card)
  }
  return [...topics]
}

function sourceURL(raw) {
  try {
    const url = new URL(raw)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : null
  } catch {
    return null
  }
}

function CardDetails({ token, entry, onSessionExpired }) {
  const [result, setResult] = useState(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function open() {
    setPending(true)
    setError('')
    try {
      const card = await api.groupInsight(token, entry.company_id, entry.id)
      const trace = await api.groupTrace(token, entry.company_id, entry.id).catch((err) => {
        if (err.status === 401) throw err
        return null
      })
      setResult({ card, trace })
    } catch (err) {
      if (err.status === 401) onSessionExpired()
      else setError('Карточку не удалось загрузить')
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="group-card">
      <strong>{entry.headline}</strong>
      {entry.impact && <p>{entry.impact}</p>}
      {entry.action && <p><b>Следующий шаг</b> · {entry.action}</p>}
      {result ? (
        <details open>
          <summary>Источники и история</summary>
          <ul>
            {(result.card.sources ?? []).filter((source) => sourceURL(source.url)).map((source) => (
              <li key={source.id}><a href={sourceURL(source.url)} target="_blank" rel="noreferrer">{source.title}</a></li>
            ))}
          </ul>
          {result.trace?.steps?.length > 0 ? (
            <ol>{result.trace.steps.map((step) => <li key={step.seq}>{step.summary || step.name}</li>)}</ol>
          ) : <p>История карточки недоступна.</p>}
        </details>
      ) : <button type="button" disabled={pending} onClick={open}>{pending ? 'Загрузка…' : 'Источники и история'}</button>}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}

function Topic({ entry, companies, user, onSessionExpired }) {
  const [key, topic] = entry
  return (
    <article className="group-topic" key={key}>
      <h2>{topic.title}</h2>
      {[...topic.byCompany].map(([id, cards]) => (
        <section key={id} className="group-company">
          <h3>{id} · {companies.get(id)}</h3>
          {cards.map((card) => <CardDetails key={card.id} token={user.token} entry={card} onSessionExpired={onSessionExpired} />)}
        </section>
      ))}
    </article>
  )
}

export default function GroupExecutivePage({ user, onLogout, onSessionExpired }) {
  const [overview, setOverview] = useState(null)
  const [error, setError] = useState('')
  const [company, setCompany] = useState('')
  const [attempt, setAttempt] = useState(0)
  const expire = useEffectEvent(onSessionExpired)
  useEffect(() => {
    const ctl = new AbortController()
    api.groupOverview(user.token, { signal: ctl.signal }).then(setOverview).catch((err) => {
      if (!ctl.signal.aborted) {
        if (err.status === 401) expire()
        else setError(err.message || 'Ошибка загрузки группы')
      }
    })
    return () => ctl.abort()
  }, [user.token, attempt])

  const companies = new Map(overview?.companies.map((item) => [item.id, item.name]))
  const topics = topicsFor(overview?.cards.filter((card) => !company || card.company_id === company) ?? [])
  const renderTopic = (entry) => <Topic key={entry[0]} entry={entry} companies={companies} user={user} onSessionExpired={onSessionExpired} />
  return (
    <main className="group-executive">
      <header className="group-top"><span>RADAR</span><button type="button" onClick={onLogout}>Выйти</button></header>
      <div className="group-intro">
        <h1>{overview?.label ?? 'Обзор группы'}</h1>
        <p>{roles[user.role] ?? user.role}{overview && ' · ' + overview.companies.length + ' компании в обзоре'}</p>
      </div>
      {error && <div role="alert">{error} <button type="button" onClick={() => { setError(''); setAttempt((n) => n + 1) }}>Обновить</button></div>}
      {!overview && !error && <p role="status">Загружаем обзор…</p>}
      {overview && (
        <>
          <label className="group-filter">Компания{' '}
            <select value={company} onChange={(e) => setCompany(e.target.value)}>
              <option value="">Вся группа</option>
              {[...companies.keys()].map((id) => <option key={id} value={id}>{id} · {companies.get(id)}</option>)}
            </select>
          </label>
          {!topics.length && <p>Опубликованных карточек пока нет.</p>}
          {topics.slice(0, 3).map(renderTopic)}
          {topics.length > 3 && <details className="group-more"><summary>Остальные темы</summary>{topics.slice(3).map(renderTopic)}</details>}
        </>
      )}
    </main>
  )
}
