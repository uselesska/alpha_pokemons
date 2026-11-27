import { useCallback, useEffect, useEffectEvent, useState } from 'react'
import AiDisclaimer from '../components/AiDisclaimer.jsx'
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { accounts } from '../data/mock.js'
import { api } from '../shared/api/client.js'
import { LEVEL, dateFormat, impactTags, plural, relevanceExplanation } from '../shared/lib/insight.js'
import UserMenu from '../components/UserMenu.jsx'
import RelevanceScore from '../components/RelevanceScore.jsx'
import FeedPreparation from '../components/FeedPreparation.jsx'
import ModelBudgetPanel from '../components/ModelBudgetPanel.jsx'
import InsightsFeed from './InsightsFeed.jsx'
import ProfilePage from './ProfilePage.jsx'
import InsightPage from './InsightPage.jsx'
import AdminCompaniesPage from './AdminCompaniesPage.jsx'
import EventCorpusPage from './EventCorpusPage.jsx'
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

function greeting(date) {
  const h = date.getHours()
  if (h >= 5 && h < 12) return 'Доброе утро'
  if (h >= 12 && h < 18) return 'Добрый день'
  if (h >= 18 && h < 23) return 'Добрый вечер'
  return 'Доброй ночи'
}

function useNow(intervalMs = 60_000) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), intervalMs)
    return () => clearInterval(id)
  }, [intervalMs])
  return now
}

const FEED_LIMIT = 3

// Виджет на главной — первые карточки ленты (GET /feed?limit=3). Ленты нет у администратора.
function useFeed(user, onSessionExpired) {
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => setRevision((value) => value + 1), [])
  // Результат помечаем токеном: после смены учётки старая лента не показывается, пока грузится новая.
  const [feed, setFeed] = useState({ token: null })
  const hasFeed = user.accessRole === 'company_user'
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    if (!hasFeed) return
    const ctrl = new AbortController()
    api.feed(user.token, { limit: FEED_LIMIT }, { signal: ctrl.signal })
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
  }, [user.token, hasFeed, revision])

  if (!hasFeed) return { status: 'unavailable', items: [], total: 0 }
  if (feed.token !== user.token) return { status: 'loading', items: [], total: 0 }
  return { items: [], total: 0, ...feed, reload }
}

function bannerTitle({ status, total }) {
  switch (status) {
    case 'ready':
      return total > 0
        ? `${total} ${plural(total, 'событие может', 'события могут', 'событий могут')} повлиять на ваш бизнес`
        : 'Проверенных инсайтов пока нет'
    case 'unavailable':
      return 'Выберите компанию и посмотрите, как банк её видит'
    case 'error':
      return 'Не удалось загрузить инсайты'
    default:
      return 'Ищем события, которые могут повлиять на ваш бизнес'
  }
}

const EMPTY_TEXT = {
  loading: 'Загружаем инсайты…',
  ready: 'Проверенных инсайтов пока нет — загляните позже.',
  unavailable: 'У администратора нет своей ленты: она строится для компании. Выберите компанию в разделе «Компании».',
  error: 'Сервер не ответил. Попробуйте обновить страницу.',
}

const insightPath = (id) => `/cabinet/insights/${encodeURIComponent(id)}`

// «Назад» внутри сервиса — шаг по истории браузера; если страницу открыли по ссылке, истории нет — идём в fallback.
function useBack(fallback) {
  const navigate = useNavigate()
  const location = useLocation()
  return () => (location.state?.inApp ? navigate(-1) : navigate(fallback))
}

function HomePage({ user, onSessionExpired }) {
  const navigate = useNavigate()
  const now = useNow()
  const feed = useFeed(user, onSessionExpired)
  const admin = isAdmin(user)
  const openFeed = () => navigate(admin ? '/cabinet/companies' : '/cabinet/insights')

  return (
    <main className="content">
      <h1 className="content__greeting">{greeting(now)}</h1>
      <FeedPreparation key={user.token} user={user} onChange={feed.reload} />

      <div className="content__grid">
        <div className="content__left">
          <section className="banner">
            <div className="banner__text">
              <h2 className="banner__title">{bannerTitle(feed)}</h2>
              <p className="banner__desc">
                Персональные инсайты: как отраслевые события, контрагенты и ваши банковские продукты влияют на ваш бизнес
              </p>
              <button type="button" className="btn banner__button" onClick={openFeed}>
                {admin ? 'Открыть компании' : 'Открыть ленту'}
              </button>
            </div>
            <img className="banner__image" src={`${A}/stars.png`} alt="" />
          </section>

          <section className="panel insights">
            <div className="panel__head">
              <h2 className="panel__title">Главное для вас на сегодня</h2>
              <button type="button" className="btn btn--dark btn--small" onClick={openFeed}>
                {admin ? 'Компании' : 'Все инсайты'}
              </button>
            </div>
            {feed.items.length > 0 ? (
              <ul className="insights__list">
                {feed.items.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className="insight"
                      onClick={() => navigate(insightPath(item.id), { state: { inApp: true } })}
                    >
                      <span className="insight__meta">
                        {impactTags(item.impact.direction).map((tag) => (
                          <span key={tag.className} className={`tag ${tag.className}`}>{tag.label}</span>
                        ))}
                        <span className="insight__level">Сила влияния {LEVEL[item.impact.level]}</span>
                        <span className="insight__source">
                          {dateFormat.format(new Date(item.event.published_at))}
                        </span>
                      </span>
                      <span className="insight__title">{item.headline}</span>
                      <RelevanceScore relevance={item.relevance} compact />
                      <span className="insight__desc">{relevanceExplanation(item.relevance, item.highlights.filter((claim) => claim.kind !== 'alfa_view'))}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="insights__empty">{EMPTY_TEXT[feed.status]}</p>
            )}
            {feed.items.length > 0 && <AiDisclaimer variant="compact" />}
          </section>
        </div>

        {admin && <ModelBudgetPanel key={user.token} token={user.token} onSessionExpired={onSessionExpired} />}
        {/* Счета — счета компании; у администратора компании нет. */}
        {!admin && (
          <section className="panel accounts">
            <h2 className="panel__title">Демонстрационные счета</h2>
            <ul className="accounts__list">
              {accounts.map((acc) => (
                <li key={acc.id} className="account-row">
                  <div>
                    <p className="account-row__title">{acc.title}</p>
                    <p className="account-row__number">{acc.number}</p>
                  </div>
                  <p className="account-row__balance">{acc.balance}</p>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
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
      onOpenInsight={(id) => navigate(insightPath(id), { state: { inApp: true } })}
    />
  )
}

function InsightRoute({ user, onSessionExpired }) {
  const { insightId } = useParams()
  const back = useBack('/cabinet/insights')
  return <InsightPage user={user} insightId={insightId} onBack={back} onSessionExpired={onSessionExpired} />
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

export default function CabinetPage({ user, onLogout, onSwitchUser, onSessionExpired }) {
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
          <img className="logo" src={`${A}/logo.svg`} alt="Альфа-Банк" />
          <img className="sidebar__logo-compact" src={`${A}/logo-compact.svg`} alt="" />
          <button type="button" className="sidebar__close" aria-label="Закрыть меню" onClick={() => setMenuOpen(false)}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </button>
        </div>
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
        <nav id="sidebar-navigation" className="sidebar__nav">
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
            <p className="topbar__company" title={user.company}>{user.company}</p>
          </div>
          <UserMenu key={user.login} user={user} onSwitch={onSwitchUser} onLogout={handleLogout} />
        </header>

        <Routes>
          <Route index element={<HomePage user={user} onSessionExpired={onSessionExpired} />} />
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
