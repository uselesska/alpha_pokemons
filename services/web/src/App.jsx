import { useEffect, useState } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import LoginPage from './pages/LoginPage.jsx'
import CabinetPage from './pages/CabinetPage.jsx'
import GroupExecutivePage from './pages/GroupExecutivePage.jsx'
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

// Куда вернуть после входа: адрес, с которого перенаправили на вход (ссылка на карточку и т. п.).
function redirectTarget(location) {
  const from = location.state?.from
  return from ? `${from.pathname}${from.search ?? ''}` : '/cabinet'
}

function LoginRoute({ user, onLogin }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const switchTo = params.get('login')
  const target = redirectTarget(location)
  if (user && !switchTo) return <Navigate to={target} replace />
  return (
    <LoginPage
      key={switchTo ?? ''}
      initialLogin={switchTo}
      onLogin={onLogin}
      redirectTo={target}
      onCancel={user ? () => navigate('/cabinet') : undefined}
    />
  )
}

function RequireUser({ user, children }) {
  const location = useLocation()
  if (!user) return <Navigate to="/" replace state={{ from: location }} />
  return children
}

export default function App() {
  const [user, setUser] = useState(null)
  // Без сохранённой сессии сразу показываем вход; с ней — ждём /me, чтобы не мигнуть экраном входа.
  const [ready, setReady] = useState(() => currentSession() === null)
  const navigate = useNavigate()
  const location = useLocation()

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
        // Карточка принадлежит прежней компании — у новой учётки её нет, поэтому возвращаемся в ленту.
        if (location.pathname.startsWith('/cabinet/insights/')) navigate('/cabinet/insights')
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
    dropSession(user.login, user.token)
    setUser((current) => current?.token === user.token ? null : current)
  }

  if (!ready) return null

  return (
    <Routes>
      <Route path="/" element={<LoginRoute user={user} onLogin={login} />} />
      {/* Разделы кабинета — вложенные адреса /cabinet/..., их разбирает CabinetPage. */}
      <Route
        path="/cabinet/*"
        element={(
          <RequireUser user={user}>
            {user?.accessRole === 'group_user'
              ? <GroupExecutivePage key={user.token} user={user} onLogout={logout} onSessionExpired={sessionExpired} />
              : user && <CabinetPage key={user.token} user={user} onLogout={logout} onSwitchUser={switchUser} onSessionExpired={sessionExpired} />}
          </RequireUser>
        )}
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
