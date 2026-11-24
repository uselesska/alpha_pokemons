import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { demoCompanies, roleLabel } from '../data/mock.js'
import { searchDemoCompanies } from '../shared/lib/companySearch.js'
import './LoginPage.css'

const ERRORS = {
  invalid_credentials: 'Неверный логин или пароль',
  network_error: 'Сервер недоступен, попробуйте позже',
}

function companyForLogin(login) {
  return demoCompanies.find((company) => company.roles.some((item) => item.login === login))
}

export default function LoginPage({ onLogin, onCancel, initialLogin = null, redirectTo = '/cabinet' }) {
  const initialCompany = companyForLogin(initialLogin)
  const [selected, setSelected] = useState(initialLogin)
  const [companyQuery, setCompanyQuery] = useState(initialCompany?.id ?? '')
  const [password, setPassword] = useState('')
  const [passwordVisible, setPasswordVisible] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const navigate = useNavigate()
  const { company, matches, noMatches } = searchDemoCompanies(companyQuery)
  const role = company?.roles.find((item) => item.login === selected)?.role ?? ''

  const chooseCompany = (value) => {
    setCompanyQuery(value)
    setSelected('')
    setError(null)
  }

  const chooseRole = (value) => {
    setSelected(company?.roles.find((item) => item.role === value)?.login ?? '')
    setError(null)
  }

  const enterLogin = (login) => {
    setSelected(login)
    setCompanyQuery(companyForLogin(login)?.id ?? '')
    setError(null)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!selected || !password || pending) return
    setPending(true)
    setError(null)
    try {
      await onLogin(selected, password)
      navigate(redirectTo, { replace: true })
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
        <p className="login__subtitle">Выберите компанию и роль</p>

        <input
          className="login__password"
          type="search"
          placeholder="Найти компанию по ID или отрасли"
          aria-label="Компания"
          value={companyQuery}
          onChange={(e) => chooseCompany(e.target.value)}
        />
        {matches.length > 0 && (
          <ul className="login__companies" aria-label="Найденные компании">
            {matches.map((item) => (
              <li key={item.id}>
                <button type="button" onClick={() => chooseCompany(item.id)}>
                  {item.id} · {item.industry} · {item.region}
                </button>
              </li>
            ))}
          </ul>
        )}
        {noMatches && (
          <p className="login__company" role="status">Компании не найдены</p>
        )}
        {company && (
          <>
            <p className="login__company">{company.industry} · {company.region}</p>
            <select
              className="login__password"
              aria-label="Роль"
              value={role}
              onChange={(e) => chooseRole(e.target.value)}
            >
              <option value="">Выберите роль</option>
              {company.roles.map((item) => (
                <option key={item.role} value={item.role}>{roleLabel(item.role)}</option>
              ))}
            </select>
          </>
        )}

        <p className="login__hint">Или введите логин вручную</p>
        <input
          type="text"
          className="login__password"
          placeholder="Логин"
          aria-label="Логин"
          autoComplete="username"
          value={selected ?? ''}
          onChange={(e) => enterLogin(e.target.value)}
        />

        <div className="login__password-field">
          <input
            type={passwordVisible ? 'text' : 'password'}
            className="login__password"
            placeholder="Пароль"
            aria-label="Пароль"
            autoComplete="current-password"
            autoCapitalize="none"
            spellCheck={false}
            value={password}
            onChange={(e) => {
              setPassword(e.target.value)
              setError(null)
            }}
          />
          <button
            type="button"
            className="login__password-toggle"
            aria-label={passwordVisible ? 'Скрыть пароль' : 'Показать пароль'}
            onClick={() => setPasswordVisible((visible) => !visible)}
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              {passwordVisible ? (
                <path d="M3 3l18 18M10.6 10.6a2 2 0 0 0 2.8 2.8M6.2 6.2A13 13 0 0 0 2 12s3.5 6 10 6a10 10 0 0 0 4-.8M9.5 6.3A10 10 0 0 1 12 6c6.5 0 10 6 10 6a14 14 0 0 1-2.8 3.4" />
              ) : (
                <>
                  <path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z" />
                  <circle cx="12" cy="12" r="2.5" />
                </>
              )}
            </svg>
          </button>
        </div>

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
