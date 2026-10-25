import { useCallback, useEffect, useEffectEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { accounts } from '../data/mock.js'
import { api } from '../shared/api/client.js'
import { dateFormat, impactTags, plural } from '../shared/lib/insight.js'
import UserMenu from '../components/UserMenu.jsx'
import RelevanceScore from '../components/RelevanceScore.jsx'
import FeedPreparation from '../components/FeedPreparation.jsx'
import InsightsFeed from './InsightsFeed.jsx'
import ProfilePage from './ProfilePage.jsx'
import InsightPage from './InsightPage.jsx'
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
      return 'Лента инсайтов доступна пользователям компаний'
    case 'error':
      return 'Не удалось загрузить инсайты'
    default:
      return 'Ищем события, которые могут повлиять на ваш бизнес'
  }
}

const EMPTY_TEXT = {
  loading: 'Загружаем инсайты…',
  ready: 'Проверенных инсайтов пока нет — загляните позже.',
  unavailable: 'У администратора нет собственной компании, поэтому персональной ленты нет.',
  error: 'Сервер не ответил. Попробуйте обновить страницу.',
}

export default function CabinetPage({ user, onLogout, onSwitchUser, onSessionExpired }) {
  const navigation = user.accessRole === 'admin' ? [...NAV, { id: 'review', label: 'Проверка карточек', icon: 'documents.svg' }] : NAV
  const [active, setActive] = useState('home')
  const [menuOpen, setMenuOpen] = useState(false)
  const navigate = useNavigate()
  const now = useNow()
  const feed = useFeed(user, onSessionExpired)
  // Карточка открывается с главной или из ленты; «Назад» возвращает туда, откуда пришли.
  const [openInsight, setOpenInsight] = useState(null)
  const showInsight = (id) => {
    setOpenInsight({ id, from: active })
    setActive('insight')
    window.scrollTo(0, 0)
  }
  // Профиль и карточка своего пункта меню не имеют — подсвечиваем раздел, из которого их открыли.
  const activeNav = active === 'profile' ? 'insights' : active === 'insight' ? openInsight.from : active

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
    setActive(id)
    setMenuOpen(false)
  }

  const handleLogout = () => {
    onLogout()
    navigate('/')
  }

  return (
    <div className="cabinet">
      <aside id="sidebar" className={`sidebar${menuOpen ? ' sidebar--open' : ''}`}>
        <div className="sidebar__head">
          <img className="logo" src={`${A}/logo.svg`} alt="Альфа-Банк" />
          <button type="button" className="sidebar__close" aria-label="Закрыть меню" onClick={() => setMenuOpen(false)}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        <nav className="sidebar__nav">
          {navigation.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item${activeNav === item.id ? ' nav-item--active' : ''}`}
              aria-current={activeNav === item.id ? 'page' : undefined}
              onClick={() => selectNav(item.id)}
            >
              <span className="nav-item__icon">
                {item.icon && <img src={`${A}/${item.icon}`} alt="" />}
              </span>
              {item.label}
            </button>
          ))}
        </nav>
        <button type="button" className="nav-item sidebar__logout" onClick={handleLogout}>
          <span className="nav-item__icon">
            <img src={`${A}/logout.svg`} alt="" />
          </span>
          Выйти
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
            <p className="topbar__company">{user.company}</p>
          </div>
          <UserMenu user={user} onSwitch={onSwitchUser} onLogout={handleLogout} />
        </header>

        {IN_PROGRESS.has(active) ? (
          <main className="content">
            <h1 className="content__greeting">{NAV.find((item) => item.id === active).label}</h1>
            <p className="content__stub">Этот раздел пока в разработке</p>
          </main>
        ) : active === 'review' && user.accessRole === 'admin' ? (
          <ReviewPage user={user} />
        ) : active === 'insight' ? (
          <InsightPage
            user={user}
            insightId={openInsight.id}
            onBack={() => setActive(openInsight.from)}
            onSessionExpired={onSessionExpired}
          />
        ) : active === 'profile' ? (
          <ProfilePage user={user} onBack={() => setActive('insights')} onSessionExpired={onSessionExpired} />
        ) : active === 'insights' ? (
          <InsightsFeed
            user={user}
            onSessionExpired={onSessionExpired}
            onOpenProfile={() => setActive('profile')}
            onOpenInsight={showInsight}
          />
        ) : (
        <main className="content">
          <h1 className="content__greeting">{greeting(now)}</h1>
          <FeedPreparation user={user} onChange={feed.reload} />

          <div className="content__grid">
            <div className="content__left">
              <section className="banner">
                <div className="banner__text">
                  <h2 className="banner__title">{bannerTitle(feed)}</h2>
                  <p className="banner__desc">
                    Персональные инсайты: как отраслевые события, контрагенты и ваши банковские продукты влияют на ваш бизнес
                  </p>
                  <button type="button" className="banner__button" onClick={() => setActive('insights')}>
                    Открыть ленту
                  </button>
                </div>
                <img className="banner__image" src={`${A}/stars.png`} alt="" />
              </section>

              <section className="panel insights">
                <div className="panel__head">
                  <h2 className="panel__title">Главное для вас на сегодня</h2>
                  <button type="button" className="pill" onClick={() => setActive('insights')}>
                    Все инсайты
                  </button>
                </div>
                {feed.items.length > 0 ? (
                  <ul className="insights__list">
                    {feed.items.map((item) => {
                      return (
                        <li key={item.id}>
                          <button type="button" className="insight" onClick={() => showInsight(item.id)}>
                            <span className="insight__meta">
                              {impactTags(item.impact.direction).map((tag) => (
                                <span key={tag.className} className={`tag ${tag.className}`}>{tag.label}</span>
                              ))}
                              <span className="insight__source">
                                {dateFormat.format(new Date(item.event.published_at))}
                              </span>
                            </span>
                            <span className="insight__title">{item.headline}</span>
                            <RelevanceScore relevance={item.relevance} compact />
                            <span className="insight__desc">{item.highlights[0]?.text ?? item.relevance.explanation}</span>
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                ) : (
                  <p className="insights__empty">{EMPTY_TEXT[feed.status]}</p>
                )}
              </section>
            </div>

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
          </div>
        </main>
        )}
      </div>
    </div>
  )
}
