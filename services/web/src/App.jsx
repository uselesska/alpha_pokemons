import { useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import LoginPage from './pages/LoginPage.jsx'
import CabinetPage from './pages/CabinetPage.jsx'
import { users } from './data/mock.js'

const STORAGE_KEY = 'alfa:userId'

function loadUser() {
  try {
    const id = Number(localStorage.getItem(STORAGE_KEY))
    return users.find((u) => u.id === id) ?? null
  } catch {
    return null
  }
}

export default function App() {
  const [user, setUser] = useState(loadUser)

  const login = (u) => {
    setUser(u)
    try { localStorage.setItem(STORAGE_KEY, String(u.id)) } catch { /* ignore */ }
  }

  const logout = () => {
    setUser(null)
    try { localStorage.removeItem(STORAGE_KEY) } catch { /* ignore */ }
  }

  return (
    <Routes>
      <Route path="/" element={user ? <Navigate to="/cabinet" replace /> : <LoginPage onLogin={login} />} />
      <Route path="/cabinet" element={user ? <CabinetPage user={user} onLogout={logout} onSwitchUser={login} /> : <Navigate to="/" replace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
