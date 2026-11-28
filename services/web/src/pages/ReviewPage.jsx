import { distinctGaps, evidenceText } from '../shared/lib/insight.js'
import { ROLE_LABELS } from '../data/mock.js'
import { useEffect, useEffectEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../shared/api/client.js'
import Claim from '../components/Claim.jsx'
import SourceItem from '../components/SourceItem.jsx'
import NewsIntake from '../components/NewsIntake.jsx'
import './ReviewPage.css'

const PAGE_SIZE = 50
const STATUS = { published: 'Опубликована', review_required: 'Ожидает проверки', approved: 'Опубликована', rejected: 'Отклонена' }
const TOPIC = { key_rate: 'Ключевая ставка', commodity_prices: 'Цены на сырьё', labour_market: 'Рынок труда' }
const JOB_STATUS = { queued: 'В очереди', running: 'Обрабатывается', failed: 'Техническая ошибка', completed: 'Проверка завершена', candidate: 'Карточка сформирована', relevant: 'Применимо к компании', not_relevant: 'Связь не подтверждена', insufficient_data: 'Недостаточно данных' }

export default function ReviewPage({ user, onSessionExpired }) {
  const [showPublished, setShowPublished] = useState(true)
  const [published, setPublished] = useState(null)
  const [publishedError, setPublishedError] = useState(false)
  const [pageIndex, setPageIndex] = useState(0)
  const [items, setItems] = useState([])
  const [listReady, setListReady] = useState(false)
  const [jobs, setJobs] = useState([])
  const [jobsError, setJobsError] = useState(false)
  const [preview, setPreview] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [previewError, setPreviewError] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [listError, setListError] = useState(false)
  const [decision, setDecision] = useState('')
  const [revision, setRevision] = useState(0)
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const controller = new AbortController()
    let timer
    const load = async () => {
      try {
        const data = await api.publishedCards(user.token, pageIndex * PAGE_SIZE, PAGE_SIZE, { signal: controller.signal })
        if (controller.signal.aborted) return
        const lastPage = Math.max(0, Math.ceil(data.total / PAGE_SIZE) - 1)
        if (pageIndex > lastPage) setPageIndex(lastPage)
        else setPublished({ ...data, pageIndex })
        setPublishedError(false)
      } catch (failure) {
        if (controller.signal.aborted) return
        if (failure.status === 401) expire()
        else setPublishedError(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 10000)
      }
    }
    load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [pageIndex, user.token, revision])

  const togglePublished = () => {
    setShowPublished((shown) => !shown)
    setSelectedId(null)
    setPreview(null)
    setPreviewError('')
    setConfirmed(false)
    setError('')
    setDecision('')
  }
  useEffect(() => {
    const controller = new AbortController()
    let timer
    const load = async () => {
      try {
        const data = await api.reviewCandidates(user.token, { signal: controller.signal })
        if (controller.signal.aborted) return
        setItems(data.items)
        setListReady(true)
        setListError(false)
      } catch (failure) {
        if (controller.signal.aborted) return
        if (failure.status === 401) expire()
        else setListError(true)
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
    const controller = new AbortController()
    let timer
    const refresh = async () => {
      try {
        const data = await api.processingJobs(user.token, { signal: controller.signal })
        if (controller.signal.aborted) return
        setJobs(data.items)
        setJobsError(false)
      } catch (failure) {
        if (controller.signal.aborted) return
        if (failure.status === 401) expire()
        else setJobsError(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 10000)
      }
    }
    refresh()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [user.token])
  const open = async (id) => {
    setSelectedId(id)
    setPreviewError('')
    setError(''); setDecision(''); setConfirmed(false); setPreview(null); setPending(true)
    try {
      const loadCard = showPublished ? api.publishedCard : api.reviewCandidate
      setPreview(await loadCard(user.token, id))
    }
    catch (failure) {
      if (failure.status === 401) {
        onSessionExpired()
        return
      }
      setPreviewError(failure.status === 404
        ? 'Сервер не нашёл карточку. Список обновится автоматически.'
        : 'Не удалось загрузить полный предпросмотр.')
    }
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
    } catch (failure) {
      if (failure.status === 401) {
        onSessionExpired()
        return
      }
      setError('Не удалось подтвердить сохранение решения. Откройте карточку заново.')
      return
    } finally { setPending(false) }

    const status = approve ? 'approved' : 'rejected'
    setItems((current) => current.map((item) =>
      item.id === preview.candidate_id ? { ...item, verification_status: status } : item))
    setDecision(approve ? 'Карточка опубликована.' : 'Карточка отклонена.')
    setPreview(null)
    setSelectedId(null)
    setConfirmed(false)
    setRevision((value) => value + 1)
  }
  const card = preview?.card
  const currentPage = published?.pageIndex === pageIndex ? published.items : null
  const visibleItems = showPublished
    ? currentPage ?? []
    : items.filter((item) => item.verification_status !== 'approved')
  const hasCards = visibleItems.length > 0
  const selected = visibleItems.find((item) => item.id === selectedId)
  const sourceIndex = new Map((card?.sources ?? []).map((source, index) => [source.id, index + 1]))
  const onSource = (id) => document.getElementById(`src-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  const sections = card ? [
    ['Что произошло', card.event.facts], ['Почему применимо', card.why_it_matters], ['Риски', card.risks],
    ['Возможности', card.opportunities], ['Вопросы для роли', card.actions], ['Историческая позиция банка', card.bank_view],
  ] : []
  return (
    <main className="content review-page">
      <h1>Проверка карточек</h1>
      <p>Опубликовано карточек: {published?.total ?? '—'}. Ожидают проверки: {items.filter((item) => item.verification_status === 'review_required').length}.</p>
      <button type="button" className="btn btn--soft" onClick={togglePublished} disabled={pending}>
        {showPublished ? 'Кандидаты на проверку' : 'Опубликованные карточки'}
      </button>
      {publishedError && <p role="alert">Не удалось обновить опубликованные карточки.</p>}
      <div className="review-page__intake" hidden={showPublished}><NewsIntake token={user.token} /></div>
      <details className="news-intake" hidden={showPublished}>
        <summary>История обработки новостей</summary>
        {jobsError && <p role="alert">Не удалось обновить историю обработки. Повторим автоматически.</p>}
        {jobs.map((job) => <section key={job.id}>
          <h3>{job.kind === 'analysis' ? <Link to={`/cabinet/analyses/${job.id}`} state={{ inApp: true }}>{job.title}</Link> : job.title}</h3>
          <p>{job.company_id} · {ROLE_LABELS[job.role] ?? 'Роль не указана'} · {JOB_STATUS[job.outcome] ?? JOB_STATUS[job.status] ?? 'Статус неизвестен'}</p>
          {job.explanation && <p>{evidenceText(job.explanation)}</p>}
        </section>)}
      </details>
      {error && <p role="alert">{error}</p>}
      {decision && <p role="status">{decision}</p>}
      {listError && <p role="alert">Не удалось обновить список карточек. Следующая попытка через несколько секунд.</p>}
      {!showPublished && !hasCards && !listError && <p role="status">
        {listReady ? 'Рабочих карточек пока нет.' : 'Загружаем рабочие карточки…'}
      </p>}
      {showPublished && !publishedError && !currentPage && <p role="status">Загружаем опубликованные карточки…</p>}
      {showPublished && currentPage?.length === 0 && <p role="status">Опубликованных карточек пока нет.</p>}
      {(hasCards || pending || card || previewError) && <div className="review-layout">
        <section aria-label="Список карточек" className="review-list">
          {visibleItems.map((item) => <button type="button" key={item.id} onClick={() => open(item.id)} aria-pressed={item.id === selectedId} disabled={pending}>
            <strong className="review-card__title">{item.title}</strong>
            <span className="review-card__company">{item.company_id} · {ROLE_LABELS[item.role] ?? 'Роль не указана'}</span>
            {!showPublished && <span className="review-card__meta">
              <span className="review-card__status" data-status={item.verification_status}>{STATUS[item.verification_status] ?? 'Статус неизвестен'}</span>
              {TOPIC[item.topic] && <span>{TOPIC[item.topic]}</span>}
            </span>}
          </button>)}
          {showPublished && published?.total > PAGE_SIZE && (
            <nav aria-label="Страницы опубликованных карточек">
              <button type="button" className="btn btn--soft btn--small" disabled={pending || pageIndex === 0} onClick={() => setPageIndex((index) => index - 1)}>Назад</button>
              <span> Страница {pageIndex + 1} из {Math.ceil(published.total / PAGE_SIZE)} </span>
              <button type="button" className="btn btn--soft btn--small" disabled={pending || (pageIndex + 1) * PAGE_SIZE >= published.total} onClick={() => setPageIndex((index) => index + 1)}>Далее</button>
            </nav>
          )}
        </section>
        <section className={`review-preview${!card && !pending && !previewError ? ' review-preview--empty' : ''}`} aria-label="Просмотр карточки">
          {pending && <p role="status">Сохраняем или загружаем…</p>}
          {hasCards && !card && !pending && !previewError && <p>Выберите карточку, чтобы открыть предпросмотр.</p>}
          {!pending && previewError && (
            <div className="review-preview__fallback">
              {selected && <>
                <h2>{selected.title}</h2>
                <p>{selected.company_id} · {ROLE_LABELS[selected.role] ?? 'Роль не указана'} · {STATUS[showPublished ? 'published' : selected.verification_status] ?? 'Статус неизвестен'}</p>
              </>}
              <p role="alert">{previewError}</p>
              {selected && <button type="button" className="btn btn--soft" onClick={() => open(selected.id)}>Повторить загрузку</button>}
            </div>
          )}
          {card && <>
            <h2>{card.headline}</h2>
            <p>{card.company_id} · {ROLE_LABELS[card.role] ?? 'Роль не указана'} · {STATUS[preview.status] ?? 'Статус неизвестен'}</p>
            {preview.status === 'published' && Number.isFinite(card.relevance?.score) &&
              <p>Индекс релевантности: {Math.round(card.relevance.score * 100)} из 100</p>}
            {preview.disclosure && <p className="review-disclosure">{preview.disclosure}</p>}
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
      </div>}
    </main>
  )
}
