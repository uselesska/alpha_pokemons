import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { accounts, insights } from '../data/mock.js'
import UserMenu from '../components/UserMenu.jsx'
import './CabinetPage.css'

const A = '/assets/cabinet'

const NAV = [
  { id: 'home', label: 'Главная', icon: 'home.svg' },
  { id: 'accounts', label: 'Счета', icon: 'wallet.svg' },
  { id: 'payments', label: 'Платежи', icon: 'payments.svg' },
  { id: 'documents', label: 'Документы', icon: 'documents.svg' },
  { id: 'insights', label: 'Бизнес-инсайты', icon: 'insights.svg' },
]

function plural(n, one, few, many) {
  const m10 = n % 10
  const m100 = n % 100
  if (m10 === 1 && m100 !== 11) return one
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few
  return many
}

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

const TAG = {
  risk: { label: 'Риск', className: 'tag--risk' },
  opportunity: { label: 'Возможность', className: 'tag--opportunity' },
}

export default function CabinetPage({ user, onLogout, onSwitchUser }) {
  const [active, setActive] = useState('home')
  const [menuOpen, setMenuOpen] = useState(false)
  const navigate = useNavigate()
  const now = useNow()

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
          {NAV.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item${active === item.id ? ' nav-item--active' : ''}`}
              aria-current={active === item.id ? 'page' : undefined}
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

        <main className="content">
          <h1 className="content__greeting">{greeting(now)}, {user.firstName}</h1>

          <div className="content__grid">
            <div className="content__left">
              <section className="banner">
                <div className="banner__text">
                  <h2 className="banner__title">{insights.length} {plural(insights.length, 'событие может', 'события могут', 'событий могут')} повлиять на ваш бизнес</h2>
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
                <ul className="insights__list">
                  {insights.map((item) => (
                    <li key={item.id}>
                      <button type="button" className="insight">
                        <span className="insight__meta">
                          <span className={`tag ${TAG[item.type].className}`}>{TAG[item.type].label}</span>
                          <span className="insight__source">{item.source}</span>
                        </span>
                        <span className="insight__title">{item.title}</span>
                        <span className="insight__desc">{item.description}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            </div>

            <section className="panel accounts">
              <h2 className="panel__title">Счета</h2>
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
      </div>
    </div>
  )
}
