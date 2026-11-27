import { useEffect, useRef, useState } from 'react'
import { roleLabel } from '../data/mock.js'
import { liveLogins } from '../shared/lib/sessions.js'
import { searchDemoCompanies } from '../shared/lib/companySearch.js'
import './UserMenu.css'

export default function UserMenu({ user, onSwitch, onLogout }) {
  const [open, setOpen] = useState(false)
  const [companyQuery, setCompanyQuery] = useState(user.companyId ?? '')
  const [role, setRole] = useState(user.role ?? '')
  const ref = useRef(null)
  const { company, matches, noMatches } = searchDemoCompanies(companyQuery)

  useEffect(() => {
    if (!open) return
    const onClick = (e) => {
      if (!ref.current?.contains(e.target)) setOpen(false)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const chooseCompany = (value) => {
    setCompanyQuery(value)
    setRole('')
  }

  const selectedLogin = company?.roles.find((item) => item.role === role)?.login
  const signedIn = open ? new Set(liveLogins()) : null

  return (
    <div className="user-menu" ref={ref}>
      <div className="user-chip">
        <div className="user-chip__text">
          <p className="user-chip__name">{roleLabel(user.role)}</p>
          {user.accessRole === 'admin' && <p className="user-chip__status">{user.login}</p>}
        </div>
        <button
          type="button"
          className="user-chip__avatar"
          aria-label="Сменить аккаунт"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          <img src="/assets/cabinet/user-avatar.svg" alt="" />
        </button>
      </div>

      {open && (
        <div className="user-menu__dropdown" role="menu">
          <p className="user-menu__title">Сменить компанию или роль</p>
          <p className="user-menu__notice user-menu__current">{user.company} · {roleLabel(user.role)}</p>
          <input
            className="user-menu__select"
            type="search"
            aria-label="Найти компанию по ID или отрасли"
            placeholder="Компания: ID или отрасль"
            value={companyQuery}
            onChange={(e) => chooseCompany(e.target.value)}
          />
          {matches.length > 0 && (
            <ul className="user-menu__companies" aria-label="Найденные компании">
              {matches.map((item) => (
                <li key={item.id}>
                  <button type="button" onClick={() => chooseCompany(item.id)}>
                    {item.id} · {item.industry} · {item.region}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {noMatches && <p className="user-menu__notice" role="status">Компании не найдены</p>}
          {company && <p className="user-menu__notice">{company.industry} · {company.region}</p>}
          <select
            className="user-menu__select"
            aria-label="Роль"
            value={role}
            disabled={!company}
            onChange={(e) => setRole(e.target.value)}
          >
            <option value="">Выберите роль</option>
            {company?.roles.map((item) => (
              <option key={item.role} value={item.role}>{roleLabel(item.role)}</option>
            ))}
          </select>
          {selectedLogin && (
            <p className="user-menu__notice">
              {selectedLogin === user.login
                ? 'Вы уже используете эту роль'
                : signedIn.has(selectedLogin) ? 'Сессия сохранена' : 'Для входа понадобится пароль'}
            </p>
          )}
          <button
            type="button"
            role="menuitem"
            className="btn btn--primary user-menu__switch"
            disabled={!selectedLogin || selectedLogin === user.login}
            onClick={() => {
              setOpen(false)
              onSwitch(selectedLogin)
            }}
          >
            Переключиться
          </button>
          <button type="button" role="menuitem" className="btn btn--soft user-menu__logout" onClick={onLogout}>
            Выйти
          </button>
        </div>
      )}
    </div>
  )
}
