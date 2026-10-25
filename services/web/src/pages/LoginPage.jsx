import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { demoAccounts, roleLabel } from '../data/mock.js'
import './LoginPage.css'

const ERRORS = {
  invalid_credentials: 'Неверный логин или пароль',
  network_error: 'Сервер недоступен, попробуйте позже',
}

export default function LoginPage({ onLogin, onCancel, initialLogin = null }) {
  const [selected, setSelected] = useState(initialLogin)
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const navigate = useNavigate()

  const select = (login) => {
    setSelected(login)
    setError(null)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!selected || !password || pending) return
    setPending(true)
    setError(null)
    try {
      await onLogin(selected, password)
      navigate('/cabinet')
    } catch (err) {
      setError(ERRORS[err.code] ?? err.message)
      setPending(false)
    }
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
          {demoAccounts.map((a) => {
            const label = roleLabel(a.role)
            return (
              <li key={a.login}>
                <button
                  type="button"
                  role="radio"
                  aria-checked={a.login === selected}
                  className={`account${a.login === selected ? ' account--selected' : ''}`}
                  onClick={() => select(a.login)}
                >
                  <span className="account__avatar">
                    <img src="/assets/login/avatar-circle.svg" alt="" />
                    <span className="account__initial">{label[0]}</span>
                  </span>
                  <span className="account__text">
                    <span className="account__name">{label}</span>
                    <span className="account__role">{a.companyId ? `${a.companyId} · ${a.login}` : a.login}</span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>

        <input
          type="text"
          className="login__password"
          placeholder="Логин"
          aria-label="Логин"
          autoComplete="username"
          value={selected ?? ''}
          onChange={(e) => { setSelected(e.target.value); setError(null) }}
        />

        <input
          type="password"
          className="login__password"
          placeholder="Пароль"
          aria-label="Пароль"
          autoComplete="current-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value)
            setError(null)
          }}
        />

        {error && <p className="login__error" role="alert">{error}</p>}

        <button type="submit" className="login__submit" disabled={!selected || !password || pending}>
          {pending ? 'Входим…' : 'Войти'}
        </button>
        {onCancel && (
          <button type="button" className="login__cancel" onClick={onCancel}>
            Вернуться в кабинет
          </button>
        )}
      </form>
    </div>
  )
}
