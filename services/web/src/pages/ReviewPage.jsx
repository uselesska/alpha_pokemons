import { distinctGaps } from '../shared/lib/insight.js'
import { useEffect, useState } from 'react'
import { api } from '../shared/api/client.js'
import Claim from '../components/Claim.jsx'
import SourceItem from '../components/SourceItem.jsx'
import NewsIntake from '../components/NewsIntake.jsx'
import './ReviewPage.css'

const STATUS = { review_required: 'Ожидает проверки', approved: 'Опубликована', rejected: 'Отклонена' }
const TOPIC = { key_rate: 'Ключевая ставка', commodity_prices: 'Цены на сырьё', labour_market: 'Рынок труда' }
const JOB_STATUS = { queued: 'В очереди', running: 'Обрабатывается', failed: 'Техническая ошибка', candidate: 'Карточка сформирована', not_relevant: 'Связь не подтверждена', insufficient_data: 'Недостаточно данных' }

export default function ReviewPage({ user }) {
  const [items, setItems] = useState([])
  const [jobs, setJobs] = useState([])
  const [preview, setPreview] = useState(null)
  const [confirmed, setConfirmed] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [listError, setListError] = useState(false)
  const [decision, setDecision] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let timer
    const load = async () => {
      try {
        const data = await api.reviewCandidates(user.token, { signal: controller.signal })
        if (controller.signal.aborted) return
        setItems(data.items)
        setListError(false)
      } catch {
        if (!controller.signal.aborted) setListError(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 10000)
      }
    }
    load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [user.token, revision])

  useEffect(() => {
    const refresh = () => api.processingJobs(user.token).then((data) => setJobs(data.items)).catch(() => {})
    refresh()
    const interval = setInterval(refresh, 10000)
    return () => clearInterval(interval)
  }, [user.token])
  const open = async (id) => {
    setError(''); setDecision(''); setConfirmed(false); setPreview(null); setPending(true)
    try { setPreview(await api.reviewCandidate(user.token, id)) }
    catch { setError('Не удалось открыть карточку. Обновите список и повторите.') }
    finally { setPending(false) }
  }
  const decide = async (approve) => {
    if (!preview || pending || (approve && !confirmed)) return
    setPending(true); setError(''); setDecision('')
    try {
      if (approve) await api.approveCandidate(user.token, preview.candidate_id, {
        candidate_hash: preview.candidate_hash, card_hash: preview.card_hash, confirm: true,
      })
      else await api.rejectCandidate(user.token, preview.candidate_id)
    } catch {
      setError('Не удалось подтвердить сохранение решения. Откройте карточку заново.')
      return
    } finally { setPending(false) }

    const status = approve ? 'approved' : 'rejected'
    setItems((current) => current.map((item) =>
      item.id === preview.candidate_id ? { ...item, verification_status: status } : item))
    setDecision(approve ? 'Карточка опубликована.' : 'Карточка отклонена.')
    setPreview(null)
    setConfirmed(false)
    setRevision((value) => value + 1)
  }
  const card = preview?.card
  const sourceIndex = new Map((card?.sources ?? []).map((source, index) => [source.id, index + 1]))
  const onSource = (id) => document.getElementById(`src-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  const sections = card ? [
    ['Что произошло', card.event.facts], ['Почему применимо', card.why_it_matters], ['Риски', card.risks],
    ['Возможности', card.opportunities], ['Вопросы для роли', card.actions], ['Историческая позиция банка', card.bank_view],
  ] : []
  return (
    <main className="content review-page">
      <h1>Проверка карточек</h1>
      <p>Карточки автоматически проходят проверки и публикуются в локальном демо. Здесь можно посмотреть результаты и добавить новость.</p>
      <p>Опубликовано карточек: {items.filter((item) => item.verification_status === 'approved').length}. Ожидают автоматической проверки: {items.filter((item) => item.verification_status === 'review_required').length}.</p>
      <NewsIntake token={user.token} />
      <details className="news-intake">
        <summary>История обработки новостей</summary>
        {jobs.map((job) => <section key={job.id}>
          <h3>{job.title}</h3><p>{job.company_id} · {job.role} · {JOB_STATUS[job.status === 'completed' ? job.outcome : job.status]}</p>
          {job.explanation && <p>{job.explanation}</p>}
        </section>)}
      </details>
      {error && <p role="alert">{error}</p>}
      {decision && <p role="status">{decision}</p>}
      {listError && <p role="alert">Не удалось обновить список карточек. Следующая попытка через несколько секунд.</p>}
      <div className="review-layout">
        <section aria-label="Список карточек" className="review-list">
          {items.map((item) => <button type="button" key={item.id} onClick={() => open(item.id)} disabled={pending}>
            <strong>{item.company_id} · {item.role}</strong>
            <span>{TOPIC[item.topic] ?? item.topic} · {STATUS[item.verification_status]}</span>
            <span>{item.title}</span>
          </button>)}
        </section>
        <section className="review-preview" aria-label="Просмотр карточки">
          {pending && <p role="status">Сохраняем или загружаем…</p>}
          {!card && !pending && <p>Выберите карточку слева.</p>}
          {card && <>
            <h2>{card.headline}</h2>
            <p>{card.company_id} · {card.role} · {STATUS[preview.status]}</p>
            <p className="review-disclosure">{preview.disclosure}</p>
            {sections.map(([title, claims]) => <section key={title}>
              <h3>{title}</h3>
              {claims.length ? <ul className="claims">{claims.map((claim, index) => <Claim key={index} claim={claim} sourceIndex={sourceIndex} onSource={onSource} />)}</ul> : <p>Нет подтверждённых утверждений.</p>}
            </section>)}
            <h3>Предпосылки и ограничения</h3>
            <ul>{distinctGaps(card.data_gaps).map((gap) => <li key={gap}>{gap}</li>)}</ul>
            <h3>Источники</h3>
            <ol className="sources__list">{card.sources.map((source) => <SourceItem key={source.id} source={source} n={sourceIndex.get(source.id)} />)}</ol>
            {preview.status === 'review_required' && <div className="review-actions">
              <label><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} /> Я проверил факты, применимость к компании, роль, ограничения и источники этой карточки.</label>
              <button type="button" className="btn btn--primary" onClick={() => decide(true)} disabled={!confirmed || pending}>Подтвердить и опубликовать</button>
              <button type="button" className="btn btn--soft" onClick={() => decide(false)} disabled={pending}>Отклонить</button>
            </div>}
          </>}
        </section>
      </div>
    </main>
  )
}
