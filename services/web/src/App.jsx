import { useEffect, useState } from 'react'
import { Navigate, Route, Routes, useNavigate, useSearchParams } from 'react-router-dom'
import LoginPage from './pages/LoginPage.jsx'
import CabinetPage from './pages/CabinetPage.jsx'
import { api } from './shared/api/client.js'
import { currentSession, dropSession, saveSession, sessionFor, setCurrent } from './shared/lib/sessions.js'

async function loadUser({ login, token }) {
  const me = await api.me(token)
  // Профиль нужен только для подписи компании: если он не загрузился, кабинет всё равно открываем.
  const profile = me.access_role === 'company_user' ? await api.companyProfile(token).catch(() => null) : null
  return {
    login,
    token,
    userId: me.user_id,
    companyId: me.company_id,
    role: me.business_role,
    accessRole: me.access_role,
    company: profile?.industry.okved_name ?? me.company_id ?? 'Администрирование',
    profile,
  }
}

function LoginRoute({ user, onLogin }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const switchTo = params.get('login')
  if (user && !switchTo) return <Navigate to="/cabinet" replace />
  return (
    <LoginPage
      key={switchTo ?? ''}
      initialLogin={switchTo}
      onLogin={onLogin}
      onCancel={user ? () => navigate('/cabinet') : undefined}
    />
  )
}

export default function App() {
  const [user, setUser] = useState(null)
  // Без сохранённой сессии сразу показываем вход; с ней — ждём /me, чтобы не мигнуть экраном входа.
  const [ready, setReady] = useState(() => currentSession() === null)
  const navigate = useNavigate()

  const openSession = (session) => loadUser(session).then(
    (u) => {
      setCurrent(session.login)
      setUser(u)
    },
    (err) => {
      if (err.status === 401) dropSession(session.login)
      throw err
    },
  )

  useEffect(() => {
    const session = currentSession()
    if (!session) return
    loadUser(session)
      .then(setUser, (err) => {
        if (err.status === 401) dropSession(session.login)
      })
      .finally(() => setReady(true))
  }, [])

  const login = async (loginName, password) => {
    const session = await api.login(loginName, password)
    saveSession(loginName, session)
    await openSession({ login: loginName, token: session.access_token })
  }

  const switchUser = async (loginName) => {
    const session = sessionFor(loginName)
    if (session) {
      try {
        await openSession(session)
        return
      } catch { /* сессия протухла — просим пароль */ }
    }
    navigate(`/?login=${encodeURIComponent(loginName)}`)
  }

  const logout = () => {
    if (!user) return
    api.logout(user.token).catch(() => {})
    dropSession(user.login)
    setUser(null)
  }

  const sessionExpired = () => {
    if (!user) return
    dropSession(user.login)
    setUser(null)
  }

  if (!ready) return null

  return (
    <Routes>
      <Route path="/" element={<LoginRoute user={user} onLogin={login} />} />
      <Route
        path="/cabinet"
        element={user
          ? <CabinetPage user={user} onLogout={logout} onSwitchUser={switchUser} onSessionExpired={sessionExpired} />
          : <Navigate to="/" replace />}
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
