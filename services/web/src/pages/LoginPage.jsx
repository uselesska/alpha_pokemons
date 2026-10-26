import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { demoCompanies, roleLabel } from '../data/mock.js'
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
  const [companyId, setCompanyId] = useState(initialCompany?.id ?? '')
  const [companyQuery, setCompanyQuery] = useState(initialCompany?.id ?? '')
  const [role, setRole] = useState(initialCompany?.roles.find((item) => item.login === initialLogin)?.role ?? '')
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const navigate = useNavigate()
  const company = useMemo(() => demoCompanies.find((item) => item.id === companyId), [companyId])

  const chooseCompany = (value) => {
    const match = demoCompanies.find((item) => item.id === value)
    setCompanyQuery(value)
    setCompanyId(match?.id ?? '')
    setRole('')
    setSelected('')
    setError(null)
  }

  const chooseRole = (value) => {
    setRole(value)
    setSelected(company?.roles.find((item) => item.role === value)?.login ?? '')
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
          list="demo-companies"
          placeholder="Найти компанию по ID или отрасли"
          aria-label="Компания"
          value={companyQuery}
          onChange={(e) => chooseCompany(e.target.value)}
        />
        <datalist id="demo-companies">
          {demoCompanies.map((item) => (
            <option key={item.id} value={item.id}>{`${item.industry} · ${item.region}`}</option>
          ))}
        </datalist>
        {company && <p className="login__company">{company.industry} · {company.region}</p>}

        <select
          className="login__password"
          aria-label="Роль"
          value={role}
          disabled={!company}
          onChange={(e) => chooseRole(e.target.value)}
        >
          <option value="">Выберите роль</option>
          {company?.roles.map((item) => (
            <option key={item.role} value={item.role}>{roleLabel(item.role)}</option>
          ))}
        </select>

        <p className="login__hint">Или введите логин вручную</p>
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
