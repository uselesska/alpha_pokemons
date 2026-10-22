import { useEffect, useRef, useState } from 'react'
import { demoAccounts, roleLabel } from '../data/mock.js'
import { liveLogins } from '../shared/lib/sessions.js'
import './UserMenu.css'

export default function UserMenu({ user, onSwitch, onLogout }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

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

  const choose = (login) => {
    setOpen(false)
    if (login !== user.login) onSwitch(login)
  }

  // Учётки с живой сессией переключаются сразу, для остальных попросим пароль.
  const signedIn = open ? new Set(liveLogins()) : null

  return (
    <div className="user-menu" ref={ref}>
      <div className="user-chip">
        <div className="user-chip__text">
          <p className="user-chip__name">{roleLabel(user.role)}</p>
          <p className="user-chip__status">{user.companyId ?? user.login}</p>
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
          <p className="user-menu__title">Сменить аккаунт</p>
          <ul className="user-menu__list">
            {demoAccounts.map((a) => {
              const label = roleLabel(a.role)
              const current = a.login === user.login
              return (
                <li key={a.login}>
                  <button
                    type="button"
                    role="menuitemradio"
                    aria-checked={current}
                    className={`user-menu__item${current ? ' user-menu__item--current' : ''}`}
                    onClick={() => choose(a.login)}
                  >
                    <span className="user-menu__initial">{label[0]}</span>
                    <span className="user-menu__text">
                      <span className="user-menu__name">{label}</span>
                      <span className="user-menu__role">
                        {a.companyId ?? a.login}
                        {!current && !signedIn.has(a.login) && ' · нужен пароль'}
                      </span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
          <button type="button" role="menuitem" className="user-menu__logout" onClick={onLogout}>
            Выйти
          </button>
        </div>
      )}
    </div>
  )
}
