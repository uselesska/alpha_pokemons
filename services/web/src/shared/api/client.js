const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8080').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

// Ошибки go-api приходят как application/problem+json с машиночитаемым code.
async function request(path, { token, method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'

  let res
  try {
    res = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new ApiError(0, 'network_error', 'Сервер недоступен, попробуйте позже')
  }

  if (res.status === 204) return null
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    throw new ApiError(res.status, data?.code ?? 'http_error', data?.detail ?? data?.title ?? `Ошибка ${res.status}`)
  }
  return data
}

export const api = {
  login: (login, password) => request('/auth/login', { method: 'POST', body: { login, password } }),
  logout: (token) => request('/auth/logout', { method: 'POST', token }),
  me: (token, opts) => request('/me', { token, ...opts }),
  companyProfile: (token, opts) => request('/company/profile', { token, ...opts }),
  feed: (token, { limit, impact, cursor } = {}, opts) => {
    const q = new URLSearchParams()
    if (limit) q.set('limit', String(limit))
    if (impact) q.set('impact', impact)
    if (cursor) q.set('cursor', cursor)
    const qs = q.toString()
    return request(`/feed${qs ? `?${qs}` : ''}`, { token, ...opts })
  },
}
