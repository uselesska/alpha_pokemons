import { useEffect, useRef, useState } from 'react'
import { users } from '../data/mock.js'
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

  const choose = (u) => {
    setOpen(false)
    if (u.id !== user.id) onSwitch(u)
  }

  return (
    <div className="user-menu" ref={ref}>
      <div className="user-chip">
        <div className="user-chip__text">
          <p className="user-chip__name">{user.firstName} {user.lastName}</p>
          <p className="user-chip__status">{user.role}</p>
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
            {users.map((u) => (
              <li key={u.id}>
                <button
                  type="button"
                  role="menuitemradio"
                  aria-checked={u.id === user.id}
                  className={`user-menu__item${u.id === user.id ? ' user-menu__item--current' : ''}`}
                  onClick={() => choose(u)}
                >
                  <span className="user-menu__initial">{u.firstName[0]}</span>
                  <span className="user-menu__text">
                    <span className="user-menu__name">{u.firstName} {u.lastName}</span>
                    <span className="user-menu__role">{u.role}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <button type="button" role="menuitem" className="user-menu__logout" onClick={onLogout}>
            Выйти
          </button>
        </div>
      )}
    </div>
  )
}
