import { useCallback, useEffect, useEffectEvent, useState } from 'react'
import AiDisclaimer from '../components/AiDisclaimer.jsx'
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { accounts, roleLabel } from '../data/mock.js'
import { api } from '../shared/api/client.js'
import { hasBankView, relevanceExplanation } from '../shared/lib/insight.js'
import UserMenu from '../components/UserMenu.jsx'
import InsightMeta from '../components/InsightMeta.jsx'
import FeedPreparation from '../components/FeedPreparation.jsx'
import ModelBudgetPanel from '../components/ModelBudgetPanel.jsx'
import InsightsFeed from './InsightsFeed.jsx'
import ProfilePage from './ProfilePage.jsx'
import InsightPage from './InsightPage.jsx'
import AdminCompaniesPage from './AdminCompaniesPage.jsx'
import EventCorpusPage from './EventCorpusPage.jsx'
import ExecutiveDashboard, { AccountantOverview, CfoOverview, TreasurerOverview } from './ExecutiveDashboard.jsx'
import { NewsCheckFormPage, NewsCheckResultPage } from './NewsCheckPages.jsx'
import ReviewPage from './ReviewPage.jsx'
import './CabinetPage.css'

const A = '/assets/cabinet'

const NAV = [
  { id: 'home', label: 'Главная', icon: 'home.svg' },
  { id: 'accounts', label: 'Счета', icon: 'wallet.svg' },
  { id: 'payments', label: 'Платежи', icon: 'payments.svg' },
  { id: 'documents', label: 'Документы', icon: 'documents.svg' },
  { id: 'insights', label: 'Бизнес-инсайты', icon: 'insights.svg' },
]

// У администратора нет своей компании и ленты: вместо «Бизнес-инсайтов» — выбор любой компании из набора.
const isAdmin = (user) => user.accessRole === 'admin'
const ADMIN_NAV = [
  ...NAV.map((item) => (item.id === 'insights' ? { ...item, id: 'companies', label: 'Компании' } : item)),
  { id: 'review', label: 'Проверка карточек', icon: 'documents.svg' },
  { id: 'event-corpus', label: 'Корпус событий', icon: 'event-corpus.svg' },
]

// Разделы макета Альфа-Бизнеса, которых в сервисе нет.
const IN_PROGRESS = new Set(['accounts', 'payments', 'documents'])

const FEED_LIMIT = 3

// Виджет на главной — первые карточки ленты (GET /feed?limit=3). Ленты нет у администратора.
function useFeed(user, onSessionExpired, { limit = FEED_LIMIT, impact } = {}) {
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => setRevision((value) => value + 1), [])
  // Результат помечаем токеном: после смены учётки старая лента не показывается, пока грузится новая.
  const [feed, setFeed] = useState({ token: null })
  const hasFeed = Boolean(user.companyId)
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    if (!hasFeed) return
    const ctrl = new AbortController()
    api.feed(user.token, { limit, impact }, { signal: ctrl.signal, groupCompany: user.groupCompany })
      .then((page) => setFeed({ token: user.token, status: 'ready', items: page.items, total: page.total }))
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 401) {
          expire()
          return
        }
        setFeed({ token: user.token, status: 'error' })
      })
    return () => ctrl.abort()
  }, [user.token, user.groupCompany, hasFeed, revision, limit, impact])

  if (!hasFeed) return { status: 'unavailable', items: [], total: 0 }
  if (feed.token !== user.token) return { status: 'loading', items: [], total: 0, reload }
  return { items: [], total: 0, ...feed, reload }
}

function bannerTitle({ status, total }) {
  switch (status) {
    case 'ready':
      return total > 0 ? 'События для вашей компании и роли' : 'Проверенных инсайтов пока нет'
    case 'error':
      return 'Не удалось загрузить инсайты'
    default:
      return 'Ищем события, которые могут повлиять на ваш бизнес'
  }
}

const EMPTY_TEXT = {
  loading: 'Загружаем инсайты…',
  ready: 'Проверенных инсайтов пока нет — загляните позже.',
  error: 'Сервер не ответил. Попробуйте обновить страницу.',
}

const insightPath = (id, groupCompany) => {
  const path = `/cabinet/insights/${encodeURIComponent(id)}`
  return groupCompany ? `${path}?company=${encodeURIComponent(groupCompany)}` : path
}

function homeInsightExplanation(item) {
  return relevanceExplanation(item.relevance, item.highlights.filter((claim) => claim.kind !== 'alfa_view'))
}

function mostRelevantInsight(items) {
  return items.reduce((best, item) => {
    const score = item.relevance?.score
    const bestScore = best.relevance?.score
    return Number.isFinite(score) && (!Number.isFinite(bestScore) || score > bestScore) ? item : best
  }, items[0])
}

// «Назад» внутри сервиса — шаг по истории браузера; если страницу открыли по ссылке, истории нет — идём в fallback.
function useBack(fallback) {
  const navigate = useNavigate()
  const location = useLocation()
  return () => (location.state?.inApp ? navigate(-1) : navigate(fallback))
}

function CabinetIcon({ name }) {
  return <img className="cabinet-icon" src={`${A}/${name}.svg`} alt="" />
}

const ADMIN_ACTIONS = [
  { to: '/cabinet/companies', label: 'Найти компанию', icon: 'folder-1' },
  { to: '/cabinet/review', label: 'Проверка карточек', icon: 'documents' },
  { to: '/cabinet/event-corpus', label: 'Корпус событий', icon: 'event-corpus' },
]

const GROUP_ACTIONS = [
  { to: '/cabinet/insights', label: 'Бизнес-инсайты', icon: 'insights' },
  { to: '/cabinet/profile', label: 'Профиль бизнеса', icon: 'home' },
]

function HomeActions({ items }) {
  return (
    <nav className="home-actions" aria-label="Быстрые действия">
      {items.map(({ to, label, icon }) => (
        <Link key={to} to={to} state={{ inApp: true }}>
          <CabinetIcon name={icon} />
          {label}
        </Link>
      ))}
    </nav>
  )
}

function HomeOverview({ user, feed, admin }) {
  return (
    <section className="home-overview" aria-labelledby="home-title">
      <div className={`home-overview__grid${admin ? ' home-overview__grid--admin' : ''}`}>
        <div className="overview-card overview-card--primary">
          <p className="overview-card__eyebrow">{admin ? 'Администрирование' : 'Демонстрационные счета'}</p>
          <h1 id="home-title">{admin ? 'Рабочий кабинет' : accounts[0].balance}</h1>
          {!admin && (
            <div className="overview-card__secondary">
              <span>{accounts[0].title} · {accounts[0].number}</span>
              <span>{accounts[1].balance} <small>{accounts[1].title} · {accounts[1].number}</small></span>
            </div>
          )}
          <div className="overview-card__context">
            {admin && <span className="overview-card__icon"><CabinetIcon name="folder-1" /></span>}
            <div>
              <strong>{user.company}</strong>
              <small>{admin ? user.login : roleLabel(user.role)}</small>
            </div>
          </div>
        </div>

        <div className="overview-card overview-card--radar">
          <h2>{admin ? 'Работа с инсайтами' : 'Радар влияния'}</h2>
          {admin ? (
            <ul className="overview-links">
              {ADMIN_ACTIONS.map(({ to, label }) => (
                <li key={to}><Link to={to}>{label}<span aria-hidden="true">›</span></Link></li>
              ))}
            </ul>
          ) : (
            <>
              {feed.status === 'ready' && <p className="overview-card__count">{feed.total}</p>}
              <p className="overview-card__status">{bannerTitle(feed)}</p>
              <Link className="overview-card__link" to="/cabinet/insights">Открыть ленту <span aria-hidden="true">↗</span></Link>
            </>
          )}
        </div>

        {admin && (
          <Link
            className="overview-card overview-card--profile"
            to="/cabinet/event-corpus"
            state={{ inApp: true }}
          >
            <h2>Корпус событий</h2>
            <p>Публикации и связи между событиями</p>
            <img src={`${A}/stars.png`} alt="" />
            <span className="overview-card__link">Подробнее <span aria-hidden="true">↗</span></span>
          </Link>
        )}
      </div>
      {admin && (
        <div className="home-overview__footer">
          <Link to="/cabinet/companies">Каталог компаний</Link>
        </div>
      )}
    </section>
  )
}

function HomeInsights({ feed }) {
  return (
    <section className="panel home-insights" aria-labelledby="home-insights-title">
      <div className="panel__head">
        <h3 className="panel__title" id="home-insights-title">Главное для вас на сегодня</h3>
        <Link className="panel__link tag tag--risk" to="/cabinet/insights">Все инсайты <span aria-hidden="true">›</span></Link>
      </div>
      {feed.items.length > 0 ? (
        <>
          <AiDisclaimer variant="compact" />
          <ul className="insights__list">
            {feed.items.map((item) => {
              const explanation = homeInsightExplanation(item)
              return (
                <li key={item.id}>
                  <Link className="insight" to={insightPath(item.id)} state={{ inApp: true }}>
                    <InsightMeta impact={item.impact} publishedAt={item.event.published_at} bankView={hasBankView(item)} />
                    <strong className="insight__title">{item.headline}</strong>
                    {explanation && <span className="insight__desc"><strong>Почему для вас это важно: </strong>{explanation}</span>}
                  </Link>
                </li>
              )
            })}
          </ul>
        </>
      ) : (
        <>
          <p className="insights__empty" role="status">{EMPTY_TEXT[feed.status]}</p>
          {feed.status === 'error' && <button className="btn btn--soft btn--small home-insights__retry" type="button" onClick={feed.reload}>Повторить</button>}
        </>
      )}
    </section>
  )
}

function HomeSummary({ user, feed, admin, onSessionExpired }) {
  return (
    <section aria-labelledby="home-summary-title">
      <h2 className="home-dashboard__section" id="home-summary-title">Сводка</h2>
      <div className="home-summary">
        {!admin && <HomeInsights feed={feed} />}
        {admin
          ? <ModelBudgetPanel token={user.token} onSessionExpired={onSessionExpired} />
          : !user.group && (
            <section className="panel home-preparation">
              <h3 className="panel__title">Подготовка ленты</h3>
              <FeedPreparation user={user} onChange={feed.reload} />
            </section>
          )}
      </div>
    </section>
  )
}

function HomePage({ user, onSessionExpired }) {
  const feed = useFeed(user, onSessionExpired)
  const admin = isAdmin(user)
  const executive = user.accessRole === 'company_user' && (user.role === 'ceo' || user.role === 'owner')
  const roleOverview = user.accessRole === 'company_user' && {
    cfo: CfoOverview,
    treasurer: TreasurerOverview,
    chief_accountant: AccountantOverview,
  }[user.role]
  const RoleOverview = roleOverview || HomeOverview
  const summary = <HomeSummary user={user} feed={feed} admin={admin} onSessionExpired={onSessionExpired} />
  const topInsight = executive && user.role === 'ceo' ? mostRelevantInsight(feed.items) : undefined
  const attention = topInsight && {
    headline: topInsight.headline,
    description: homeInsightExplanation(topInsight),
    to: insightPath(topInsight.id),
  }

  return (
    <main className="content home-dashboard">
      {admin && <HomeActions items={ADMIN_ACTIONS} />}
      {executive ? (
        <ExecutiveDashboard role={user.role} profile={user.profile} attention={attention} attentionStatus={EMPTY_TEXT[feed.status]}>
          {summary}
        </ExecutiveDashboard>
      ) : (
        <>
          <RoleOverview key={user.login} user={user} feed={feed} admin={admin} />
          {summary}
        </>
      )}
    </main>
  )
}

function StubPage({ section, admin }) {
  const navigate = useNavigate()
  return (
    <main className="content">
      <h1 className="content__greeting">{NAV.find((item) => item.id === section).label}</h1>
      <p className="content__stub">
        Этот раздел пока в разработке. {admin
          ? 'В разделе «Компании» можно открыть профиль и проверить новость.'
          : 'События, которые влияют на ваш бизнес, уже собраны в бизнес-инсайтах.'}
      </p>
      <button
        type="button"
        className="btn btn--primary content__stub-action"
        onClick={() => navigate(admin ? '/cabinet/companies' : '/cabinet/insights')}
      >
        {admin ? 'Открыть компании' : 'Открыть бизнес-инсайты'}
      </button>
    </main>
  )
}

function FeedRoute({ user, onSessionExpired }) {
  const navigate = useNavigate()
  return (
    <InsightsFeed
      user={user}
      onSessionExpired={onSessionExpired}
      onOpenProfile={() => navigate('/cabinet/profile', { state: { inApp: true } })}
      onOpenInsight={(id, { openChat = false } = {}) => navigate(insightPath(id, user.groupCompany), { state: { inApp: true, openChat } })}
    />
  )
}

function InsightRoute({ user, onSessionExpired }) {
  const { insightId } = useParams()
  const location = useLocation()
  const back = useBack('/cabinet/insights')
  return (
    <InsightPage
      user={user}
      insightId={insightId}
      initiallyOpenChat={location.state?.openChat === true}
      onBack={back}
      onSessionExpired={onSessionExpired}
    />
  )
}

function CompanyProfileRoute({ user, onSessionExpired }) {
  const { companyId } = useParams()
  const back = useBack('/cabinet/companies')
  return <ProfilePage user={user} companyId={companyId} onBack={back} onSessionExpired={onSessionExpired} />
}

function ProfileRoute({ user, onSessionExpired }) {
  const back = useBack('/cabinet/insights')
  return <ProfilePage user={user} onBack={back} onSessionExpired={onSessionExpired} />
}

// Пункт меню по адресу: /cabinet/<раздел>/...; карточка и профиль живут внутри «Бизнес-инсайтов».
function navSection(pathname) {
  const section = pathname.replace(/^\/cabinet\/?/, '').split('/')[0]
  if (section === 'profile') return 'insights'
  if (section === 'analyses') return 'companies'
  return section || 'home'
}

function Cabinet({ user, onLogout, onSwitchUser, onSessionExpired, onGroupCompany }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [menuCollapsed, setMenuCollapsed] = useState(false)
  const toggleLabel = menuCollapsed ? 'Развернуть меню' : 'Свернуть меню'
  const navigate = useNavigate()
  const location = useLocation()
  const activeNav = navSection(location.pathname)

  // Новый экран открываем сверху. При «Назад» браузер сам восстанавливает прокрутку только у страниц
  // с серверной разметкой, у SPA — нет, поэтому тоже наверх: так предсказуемее.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [location.pathname])

  useEffect(() => {
    if (!menuOpen) return
    const onKey = (e) => {
      if (e.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [menuOpen])

  const selectNav = (id) => {
    navigate(id === 'home' ? '/cabinet' : `/cabinet/${id}`)
    setMenuOpen(false)
  }

  const handleLogout = () => {
    onLogout()
    navigate('/')
  }

  return (
    <div className="cabinet">
      <aside id="sidebar" className={`sidebar${menuOpen ? ' sidebar--open' : ''}${menuCollapsed ? ' sidebar--collapsed' : ''}`}>
        <div className="sidebar__head">
          <Link className="cabinet-brand" to="/cabinet" aria-label="Альфа-Бизнес — главная" onClick={() => setMenuOpen(false)}>
            <img src="/assets/login/alfa-icon.svg" alt="" />
            <span>Альфа-Бизнес</span>
          </Link>
          <button type="button" className="sidebar__close" aria-label="Закрыть меню" onClick={() => setMenuOpen(false)}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        <nav id="sidebar-navigation" className="sidebar__nav" aria-label="Разделы кабинета">
          {(isAdmin(user) ? ADMIN_NAV : NAV).map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item${activeNav === item.id ? ' nav-item--active' : ''}`}
              aria-label={item.label}
              title={item.label}
              aria-current={activeNav === item.id ? 'page' : undefined}
              onClick={() => selectNav(item.id)}
            >
              <span className="nav-item__icon">
                {item.icon && <img src={`${A}/${item.icon}`} alt="" />}
              </span>
              <span className="nav-item__label">{item.label}</span>
            </button>
          ))}
        </nav>
        <button
          type="button"
          className="nav-item sidebar__toggle"
          aria-label={toggleLabel}
          aria-controls="sidebar-navigation"
          aria-expanded={!menuCollapsed}
          title={toggleLabel}
          onClick={() => setMenuCollapsed((collapsed) => !collapsed)}
        >
          <span className="nav-item__icon">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <rect x="3" y="4" width="18" height="16" rx="3" />
              <path d="M9 4v16" />
              <path d={menuCollapsed ? 'm13 9 3 3-3 3' : 'm16 9-3 3 3 3'} />
            </svg>
          </span>
          <span className="nav-item__label">{toggleLabel}</span>
        </button>
        <button type="button" className="nav-item sidebar__logout" aria-label="Выйти" title="Выйти" onClick={handleLogout}>
          <span className="nav-item__icon">
            <img src={`${A}/logout.svg`} alt="" />
          </span>
          <span className="nav-item__label">Выйти</span>
        </button>
      </aside>
      {menuOpen && <div className="sidebar-overlay" onClick={() => setMenuOpen(false)} />}

      <div className="cabinet__main">
        <header className="topbar">
          <div className="topbar__left">
            <button
              type="button"
              className="topbar__burger"
              aria-label="Открыть меню"
              aria-controls="sidebar"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(true)}
            >
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>
            </button>
            <Link className="topbar__brand" to="/cabinet">
              <img src="/assets/login/alfa-icon.svg" alt="" />
              <span>Альфа-Бизнес</span>
            </Link>
          </div>
          <div className="topbar__right">
            {user.group ? (
              <label className="topbar__group">
                <span>{user.group.label}</span>
                <select aria-label="Компания группы" value={user.companyId} onChange={(event) => onGroupCompany(event.target.value)}>
                  {user.group.companies.map(({ id, name }) => (
                    <option key={id} value={id}>{name ? `${id} · ${name}` : id}</option>
                  ))}
                </select>
              </label>
            ) : (
              <Link className="topbar__context" to={isAdmin(user) ? '/cabinet/companies' : '/cabinet/profile'} title={user.company} state={{ inApp: true }}>
                <span className="topbar__context-icon"><CabinetIcon name={isAdmin(user) ? 'folder-1' : 'home'} /></span>
                <span className="topbar__context-text">
                  <strong>{isAdmin(user) ? 'Компании' : 'Моя компания'}</strong>
                  <small>{user.company}</small>
                </span>
              </Link>
            )}
            <UserMenu key={user.login} user={user} onSwitch={onSwitchUser} onLogout={handleLogout} />
          </div>
        </header>

        <Routes>
          <Route index element={user.group ? (
            <GroupHome user={user} onSessionExpired={onSessionExpired} />
          ) : <HomePage user={user} onSessionExpired={onSessionExpired} />} />
          {isAdmin(user) ? (
            <>
              <Route path="companies" element={<AdminCompaniesPage user={user} onSessionExpired={onSessionExpired} />} />
              <Route
                path="companies/:companyId"
                element={<CompanyProfileRoute user={user} onSessionExpired={onSessionExpired} />}
              />
              <Route
                path="companies/:companyId/check"
                element={<NewsCheckFormPage user={user} onSessionExpired={onSessionExpired} />}
              />
              <Route
                path="analyses/:analysisId"
                element={<NewsCheckResultPage user={user} onSessionExpired={onSessionExpired} />}
              />
              {/* Лента и свой профиль у администратора не строятся — ведём в «Компании». */}
              <Route path="insights/*" element={<Navigate to="/cabinet/companies" replace />} />
              <Route path="profile" element={<Navigate to="/cabinet/companies" replace />} />
              <Route path="review" element={<ReviewPage user={user} onSessionExpired={onSessionExpired} />} />
              <Route path="event-corpus" element={<EventCorpusPage user={user} onSessionExpired={onSessionExpired} />} />
            </>
          ) : (
            <>
              <Route path="insights" element={<FeedRoute user={user} onSessionExpired={onSessionExpired} />} />
              <Route path="insights/:insightId" element={<InsightRoute user={user} onSessionExpired={onSessionExpired} />} />
              <Route path="profile" element={<ProfileRoute user={user} onSessionExpired={onSessionExpired} />} />
              <Route path="companies/*" element={<Navigate to="/cabinet/insights" replace />} />
              <Route path="review" element={<Navigate to="/cabinet" replace />} />
              <Route path="event-corpus" element={<Navigate to="/cabinet" replace />} />
            </>
          )}
          {[...IN_PROGRESS].map((id) => <Route key={id} path={id} element={<StubPage section={id} admin={isAdmin(user)} />} />)}
          <Route path="*" element={<Navigate to="/cabinet" replace />} />
        </Routes>
      </div>
    </div>
  )
}

function GroupCompanyBrief({ company, user, onSessionExpired }) {
  const selected = company.id === user.companyId
  const finance = user.role === 'cfo'
  const feed = useFeed(
    { ...user, companyId: company.id, groupCompany: company.id },
    onSessionExpired,
    { limit: 1, impact: finance ? 'risk' : undefined },
  )
  const latest = feed.items[0]
  const status = finance && feed.status === 'ready' ? 'Рисков в ленте пока нет.' : EMPTY_TEXT[feed.status]

  return (
    <article className="executive-panel group-company">
      <p className="group-company__context">{company.id}{selected && ' · Выбрана'}</p>
      <h3>{company.name || company.id}</h3>
      {latest ? (
        <>
          <InsightMeta impact={latest.impact} publishedAt={latest.event.published_at} bankView={hasBankView(latest)} />
          <Link className="group-company__insight" to={insightPath(latest.id, company.id)} state={{ inApp: true }}>
            {latest.headline}
          </Link>
        </>
      ) : (
        <p className="group-company__status" role="status">{status}</p>
      )}
      {feed.status === 'error' ? (
        <button className="btn btn--soft btn--small" type="button" onClick={feed.reload}>Повторить</button>
      ) : (
        <Link className="group-company__link" to={`/cabinet/insights?company=${encodeURIComponent(company.id)}`}>
          Лента компании <span aria-hidden="true">↗</span>
        </Link>
      )}
    </article>
  )
}

function GroupRoleBrief({ stories }) {
  return (
    <div className="group-dashboard__brief">
      {stories.map((story) => (
        <article className="executive-panel group-company" key={story.id}>
          <h3>{story.headline}</h3>
          <p>{story.impact}</p>
          <p><strong>Решение для группы</strong> — {story.action}</p>
          <ul className="group-dashboard__effects">
            {story.companies.map((company) => (
              <li key={company.id}>
                <strong>{company.label} · {company.id}</strong>
                <p>{company.impact}. {company.action}</p>
                {company.card_id && (
                  <Link className="group-company__insight" to={insightPath(company.card_id, company.id)} state={{ inApp: true }}>
                    Карточка компании
                  </Link>
                )}
                {company.limitation && <p className="group-company__status">{company.limitation}</p>}
              </li>
            ))}
          </ul>
          <a className="group-company__link" href={story.source_url} target="_blank" rel="noreferrer">
            {story.source_name} <span aria-hidden="true">↗</span>
          </a>
        </article>
      ))}
    </div>
  )
}

function GroupHome({ user, onSessionExpired }) {
  const finance = user.role === 'cfo'
  const brief = user.group.brief
  return (
    <main className="content executive-dashboard group-dashboard">
      <HomeActions items={GROUP_ACTIONS} />
      <div className="executive-heading">
        <h1>{finance ? 'Финансовая сводка группы' : 'Главное по группе'}</h1>
        <span>{roleLabel(user.role)}</span>
      </div>
      <div className="executive-metrics executive-metrics--group">
        <article className="executive-metric executive-metric--attention">
          <p className="executive-metric__label">{user.group.label}</p>
          <h2>{finance ? 'Риски для финансовых решений' : 'Приоритеты для руководства'}</h2>
          <p className="executive-metric__description">
            {finance
              ? 'Оцените, как события влияют на финансирование, затраты и денежный поток компаний.'
              : 'Сверьте риски и возможности компаний перед планёркой и решениями по группе.'}
          </p>
        </article>
        <article className="executive-metric executive-metric--team">
          <h2 className="executive-metric__label">Доступные юрлица</h2>
          <p className="executive-metric__value">{user.group.companies.length}</p>
          <p className="executive-metric__description">Выбрано {user.companyId}</p>
        </article>
      </div>
      <section className="executive-section" aria-labelledby="group-companies-title">
        <h2 id="group-companies-title">{brief ? 'Что требует решения' : finance ? 'Финансовые риски по компаниям' : 'События по компаниям'}</h2>
        {brief ? (
          <>
            <p className="group-company__status">Демонстрационная сводка на основе опубликованных источников.</p>
            <GroupRoleBrief stories={brief} />
          </>
        ) : (
          <>
            <AiDisclaimer variant="compact" />
            <div className="group-dashboard__companies">
              {user.group.companies.map((company) => (
                <GroupCompanyBrief key={company.id} company={company} user={user} onSessionExpired={onSessionExpired} />
              ))}
            </div>
          </>
        )}
      </section>
    </main>
  )
}

export default function CabinetPage({ user, ...props }) {
  const storageKey = 'radar-group-company:' + user.login
  const navigate = useNavigate()
  const { pathname, search, state } = useLocation()
  const companies = user.group?.companies
  const requested = new URLSearchParams(search).get('company') ?? state?.groupCompany
  const linked = companies?.find(({ id }) => id === requested)?.id
  useEffect(() => {
    if (!linked) return
    try { sessionStorage.setItem(storageKey, linked) } catch { /* ignore */ }
  }, [linked, storageKey])

  if (!user.group) return <Cabinet user={user} {...props} />
  let selection
  try { selection = sessionStorage.getItem(storageKey) } catch { /* ignore */ }
  const active = companies.find(({ id }) => id === (linked ?? selection)) ?? companies[0]
  const choose = (id) => {
    const target = pathname.startsWith('/cabinet/insights/') ? '/cabinet/insights' : pathname
    navigate(target, { replace: true, state: { groupCompany: id } })
  }
  if (!active) return <p role="status">Для аккаунта пока нет доступных компаний. <button type="button" onClick={props.onLogout}>Выйти</button></p>
  const selectedUser = { ...user, companyId: active.id, groupCompany: active.id, company: active.name || active.id }
  return <Cabinet key={active.id} user={selectedUser} {...props} onGroupCompany={choose} />
}
