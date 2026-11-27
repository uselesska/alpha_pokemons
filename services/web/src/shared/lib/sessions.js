// Сессии храним по логину: можно переключаться между уже вошедшими учётками без повторного ввода пароля.
// Пароль не сохраняется — только Bearer-токен и срок его действия.
const STORAGE_KEY = 'alfa:sessions'

function read() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY))
    if (raw && typeof raw === 'object' && raw.tokens) return raw
  } catch { /* ignore */ }
  return { current: null, tokens: {} }
}

function write(state) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)) } catch { /* ignore */ }
}

function isAlive(session) {
  return Boolean(session?.token) && Date.parse(session.expiresAt) > Date.now()
}

export function liveLogins() {
  const { tokens } = read()
  return Object.keys(tokens).filter((login) => isAlive(tokens[login]))
}

export function currentSession() {
  const { current, tokens } = read()
  const s = current && tokens[current]
  return isAlive(s) ? { login: current, token: s.token } : null
}

export function sessionFor(login) {
  const s = read().tokens[login]
  return isAlive(s) ? { login, token: s.token } : null
}

export function saveSession(login, { access_token, expires_at }) {
  const state = read()
  state.tokens[login] = { token: access_token, expiresAt: expires_at }
  state.current = login
  write(state)
}

export function setCurrent(login) {
  const state = read()
  state.current = login
  write(state)
}

export function dropSession(login, token) {
  const state = read()
  if (token && state.tokens[login]?.token !== token) return
  delete state.tokens[login]
  if (state.current === login) state.current = null
  write(state)
}
