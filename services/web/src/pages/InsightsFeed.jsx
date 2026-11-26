import { useCallback, useEffect, useEffectEvent, useId, useState } from 'react'
import AiDisclaimer from '../components/AiDisclaimer.jsx'
import FeedPreparation from '../components/FeedPreparation.jsx'
import { api } from '../shared/api/client.js'
import { dateFormat, hasBankView, impactTags, profileLabel, relevanceExplanation } from '../shared/lib/insight.js'
import './InsightsFeed.css'
import RelevanceScore from '../components/RelevanceScore.jsx'
import { roleLabel } from '../data/mock.js'

const A = '/assets/insights'
const PAGE_SIZE = 20

const FILTERS = [
  { id: 'all', label: 'Все' },
  { id: 'risk', label: 'Риски', impact: 'risk' },
  { id: 'opportunity', label: 'Возможности', impact: 'opportunity' },
  { id: 'bank', label: 'С позиции банка', bankView: true },
]

function useFeedPages(user, filter, onSessionExpired) {
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => setRevision((value) => value + 1), [])
  const key = `${user.token}:${filter.id}:${revision}`
  const [state, setState] = useState({ key: null })
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const ctrl = new AbortController()
    api.feed(user.token, { limit: PAGE_SIZE, impact: filter.impact, bankView: filter.bankView }, { signal: ctrl.signal })
      .then((page) => {
        if (ctrl.signal.aborted) return
        setState({ key, status: 'ready', items: page.items, total: page.total, cursor: page.next_cursor, signal: ctrl.signal })
      })
      .catch((err) => {
        if (ctrl.signal.aborted) return
        if (err.status === 401) {
          expire()
          return
        }
        setState({ key, status: 'error', items: [], signal: ctrl.signal })
      })
    return () => ctrl.abort()
  }, [key, user.token, filter.impact, filter.bankView])

  const loadMore = () => {
    if (state.key !== key || !state.cursor || state.loadingMore || state.signal.aborted) return
    setState((s) => ({ ...s, loadingMore: true, pageError: false }))
    api.feed(user.token, { limit: PAGE_SIZE, impact: filter.impact, bankView: filter.bankView, cursor: state.cursor }, { signal: state.signal })
      .then((page) => setState((s) => (!state.signal.aborted && s.signal === state.signal
        ? { ...s, items: [...s.items, ...page.items], cursor: page.next_cursor, loadingMore: false }
        : s)))
      .catch((err) => {
        if (state.signal.aborted) return
        if (err.status === 401) {
          onSessionExpired()
          return
        }
        setState((s) => s.signal === state.signal ? { ...s, loadingMore: false, pageError: true } : s)
      })
  }

  if (state.key !== key || state.signal.aborted) return { status: 'loading', items: [], loadMore, reload }
  return { ...state, loadMore, reload }
}

function FeedCard({ item, onOpen }) {
  const explanation = relevanceExplanation(item.relevance, item.highlights.filter((claim) => claim.kind !== 'alfa_view'))
  return (
    <li className="feed-card">
      <div className="feed-card__body">
        <div className="feed-card__head">
          <span className="feed-card__tags">
            {impactTags(item.impact.direction).map((tag) => (
              <span key={tag.className} className={`feed-tag ${tag.className}`}>{tag.label}</span>
            ))}
            {hasBankView(item) && <span className="feed-tag feed-tag--bank">Есть позиция банка</span>}
          </span>
          <span className="feed-card__meta">
            {dateFormat.format(new Date(item.event.published_at)).toUpperCase()}
          </span>
        </div>
        <h2 className="feed-card__title">{item.headline}</h2>
        <RelevanceScore relevance={item.relevance} compact />
        {explanation && <p className="feed-card__why">
          <span className="feed-card__why-label">Почему для вас это важно: </span>
          {explanation}
        </p>}
      </div>

      <div className="feed-card__foot">
        <div className="feed-card__features">
          {/* Число признаков схема не ограничивает: может не быть ни одного. */}
          {item.relevance.matched_features.length > 0 && (
            <>
              <p className="feed-card__features-label">На вывод повлияли:</p>
              <div className="feed-card__chips">
                {item.relevance.matched_features.map((f) => (
                  <span key={f.ref} className="feed-chip">{profileLabel(f.ref, f.label)}</span>
                ))}
              </div>
            </>
          )}
        </div>
        <button type="button" className="btn btn--primary feed-card__more" onClick={() => onOpen(item.id)}>Подробнее</button>
      </div>
    </li>
  )
}

const EMPTY_TEXT = {
  loading: 'Загружаем ленту…',
  ready: 'Проверенных инсайтов под этот фильтр пока нет.',
}

export default function InsightsFeed({ user, onSessionExpired, onOpenProfile, onOpenInsight }) {
  const [filterId, setFilterId] = useState('all')
  const filterGroup = useId()
  const [publicationState, setPublicationState] = useState(null)
  const publication = publicationState?.token === user.token ? publicationState.data : null
  const filter = FILTERS.find((f) => f.id === filterId)
  const hasFeed = user.accessRole === 'company_user'
  const feed = useFeedPages(user, filter, onSessionExpired)
  const items = feed.items

  return (
    <main className="content feed">
      <div className="feed__top">
        <div className="feed__intro">
          <h1 className="feed__title">Бизнес-инсайты</h1>
          <p className="feed__subtitle">
            {user.companyId} · {roleLabel(user.role)}. Разные события для вашей компании и роли.
          </p>
          {publication && <p className="feed__subtitle">Опубликовано событий: {publication.published_events}. В обработке: {publication.processing}. Не опубликовано карточек: {publication.pending_review}.</p>}
          <AiDisclaimer variant="compact" />
          <div className="feed__filters" role="radiogroup" aria-label="Фильтр ленты">
            {FILTERS.map((f) => (
              <label
                key={f.id}
                className={`btn btn--small feed-filter${f.id === filterId ? ' feed-filter--active' : ''}`}
              >
                <input
                  type="radio"
                  name={filterGroup}
                  value={f.id}
                  checked={f.id === filterId}
                  onChange={() => setFilterId(f.id)}
                />
                {f.label}
              </label>
            ))}
          </div>
        </div>

        <section className="feed-promo">
          <img className="feed-promo__art" src={`${A}/building.png`} alt="" />
          <h2 className="feed-promo__title">Узнай признаки, влияющие на ленту</h2>
          <button type="button" className="btn btn--light feed-promo__more" onClick={onOpenProfile}>Подробнее</button>
        </section>
      </div>
      <FeedPreparation
        key={user.token}
        user={user}
        onChange={feed.reload}
        onStatus={(data) => setPublicationState({ token: user.token, data })}
      />

      {!hasFeed ? (
        <p className="insights__empty">У администратора нет собственной компании, поэтому персональной ленты нет.</p>
      ) : feed.status === 'error' ? (
        <>
          <p className="insights__empty" role="alert">Не удалось загрузить ленту.</p>
          <button type="button" className="btn btn--dark feed__more" onClick={feed.reload}>Повторить</button>
        </>
      ) : items.length > 0 ? (
        <>
          <ul className="feed__list">
            {items.map((item) => <FeedCard key={item.id} item={item} onOpen={onOpenInsight} />)}
          </ul>
          {feed.pageError && <p className="insights__empty" role="alert">Не удалось загрузить следующую страницу.</p>}
          {feed.cursor && (
            <button type="button" className="btn btn--dark feed__more" onClick={feed.loadMore} disabled={feed.loadingMore}>
              {feed.loadingMore ? 'Загружаем…' : 'Показать ещё'}
            </button>
          )}
        </>
      ) : (
        <p className="insights__empty">{EMPTY_TEXT[feed.status]}</p>
      )}
    </main>
  )
}
