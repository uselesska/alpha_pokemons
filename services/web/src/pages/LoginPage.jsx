import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { users } from '../data/mock.js'
import './LoginPage.css'

export default function LoginPage({ onLogin }) {
  const [selectedId, setSelectedId] = useState(null)
  const navigate = useNavigate()
  const selected = users.find((u) => u.id === selectedId)

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!selected) return
    onLogin(selected)
    navigate('/cabinet')
  }

  return (
    <div className="login">
      <div className="login__logo" aria-label="Альфа-Банк">
        <img className="login__logo-mark" src="/assets/login/alfa-icon.svg" alt="" />
      </div>

      <form className="login__content" onSubmit={handleSubmit}>
        <h1 className="login__title">Вход в интернет-банк</h1>
        <p className="login__subtitle">Выберите тестовую учетную запись</p>

        <ul className="login__list" role="radiogroup" aria-label="Тестовые учетные записи">
          {users.map((u) => (
            <li key={u.id}>
              <button
                type="button"
                role="radio"
                aria-checked={u.id === selectedId}
                className={`account${u.id === selectedId ? ' account--selected' : ''}`}
                onClick={() => setSelectedId(u.id)}
              >
                <span className="account__avatar">
                  <img src="/assets/login/avatar-circle.svg" alt="" />
                  <span className="account__initial">{u.firstName[0]}</span>
                </span>
                <span className="account__text">
                  <span className="account__name">{u.firstName} {u.lastName}</span>
                  <span className="account__role">{u.role}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>

        <button type="submit" className="login__submit" disabled={!selected}>
          Войти
        </button>
      </form>
    </div>
  )
}
