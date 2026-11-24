import { useCallback, useEffect, useEffectEvent, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../shared/api/client.js'
import { plural } from '../shared/lib/insight.js'
import { formatRub } from '../shared/lib/money.js'
import './AdminCompaniesPage.css'

const PAGE_SIZE = 20
const SEARCH_DELAY_MS = 300

// Поиск и фильтр живут в адресе (?query=24&large=1): переживают «Назад» из профиля и обновление страницы.
function useFilters() {
  const [params, setParams] = useSearchParams()
  const query = params.get('query') ?? ''
  const large = params.get('large') === '1'
  const update = (next) => {
    const p = new URLSearchParams()
    const q = (next.query ?? query).trim()
    if (q) p.set('query', q)
    if (next.large ?? large) p.set('large', '1')
    setParams(p, { replace: true })
  }
  return { query, large, update }
}

function useCompanies(user, query, large, onSessionExpired) {
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => setRevision((value) => value + 1), [])
  const key = `${user.token}:${query}:${large}:${revision}`
  const [state, setState] = useState({ key: null })

  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const ctrl = new AbortController()
    api.adminCompanies(user.token, { query, large, limit: PAGE_SIZE }, { signal: ctrl.signal })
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
  }, [key, user.token, query, large])

  const loadMore = () => {
    if (state.key !== key || !state.cursor || state.loadingMore || state.signal.aborted) return
    setState((s) => ({ ...s, loadingMore: true, pageError: false }))
    api.adminCompanies(user.token, { query, large, limit: PAGE_SIZE, cursor: state.cursor }, { signal: state.signal })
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

function CompanyRow({ company: c }) {
  const place = [c.location.city, c.location.region].filter(Boolean).join(', ')
  return (
    <li>
      <Link className="company-row" to={`/cabinet/companies/${c.company_id}`} state={{ inApp: true }}>
        <span className="company-row__main">
          <span className="company-row__industry">{c.industry.okved_name ?? 'Отрасль не указана'}</span>
          <span className="company-row__meta">
            {c.industry.okved_code && <span>ОКВЭД {c.industry.okved_code}</span>}
            {place && <span>{place}</span>}
            {c.group_id && <span>Группа {c.group_id}</span>}
          </span>
        </span>
        <span className="company-row__side">
          <span className="company-row__revenue">{formatRub(c.annual_revenue_rub) ?? 'Выручка неизвестна'}</span>
          {c.large_business && <span className="company-row__badge">Крупный бизнес</span>}
          <span className="company-row__id">{c.company_id}</span>
        </span>
      </Link>
    </li>
  )
}

export default function AdminCompaniesPage({ user, onSessionExpired }) {
  const { query, large, update } = useFilters()
  const [draft, setDraft] = useState(query)
  const list = useCompanies(user, query, large, onSessionExpired)

  // Ищем по мере ввода, но не на каждую букву.
  useEffect(() => {
    if (draft.trim() === query) return
    const id = setTimeout(() => update({ query: draft }), SEARCH_DELAY_MS)
    return () => clearTimeout(id)
  })

  const submit = (e) => {
    e.preventDefault()
    update({ query: draft })
  }

  return (
    <main className="content companies">
      <h1 className="page-title">Компании</h1>
      <p className="page-lead">
        Данные обезличены: названий нет, компанию узнают по отрасли, региону и масштабу.
        В профиле компании видно, с каким контекстом агент разбирает для неё новости.
      </p>

      <form className="companies__filters" role="search" onSubmit={submit}>
        <input
          className="companies__search"
          type="search"
          value={draft}
          maxLength={100}
          aria-label="Поиск компании"
          placeholder="ОКВЭД, id или слово: 24.10, Москва"
          onChange={(e) => setDraft(e.target.value)}
        />
        <label className={`companies__toggle${large ? ' companies__toggle--on' : ''}`}>
          <input type="checkbox" checked={large} onChange={(e) => update({ query: draft, large: e.target.checked })} />
          Только крупный бизнес
        </label>
      </form>

      {list.status === 'ready' && (
        <p className="companies__count" aria-live="polite">
          {list.total > 0
            ? `Найдено ${list.total} ${plural(list.total, 'компания', 'компании', 'компаний')}`
            : 'Компаний под этот запрос нет. Сократите код ОКВЭД (например, 24 вместо 24.10) или уберите фильтр «Только крупный бизнес».'}
        </p>
      )}
      {list.status === 'loading' && <p className="companies__count">Ищем компании…</p>}
      {list.status === 'error' && (
        <>
          <p className="companies__count companies__count--error" role="alert">Не удалось загрузить компании.</p>
          <button type="button" className="btn btn--dark companies__more" onClick={list.reload}>Повторить</button>
        </>
      )}

      {list.items.length > 0 && (
        <ul className="companies__list">
          {list.items.map((c) => <CompanyRow key={c.company_id} company={c} />)}
        </ul>
      )}
      {list.pageError && <p className="companies__count companies__count--error" role="alert">Не удалось загрузить следующую страницу.</p>}
      {list.cursor && (
        <button type="button" className="btn btn--dark companies__more" onClick={list.loadMore} disabled={list.loadingMore}>
          {list.loadingMore ? 'Загружаем…' : 'Показать ещё'}
        </button>
      )}
    </main>
  )
}
