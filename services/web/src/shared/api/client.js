const BASE_URL = (import.meta.env?.VITE_API_BASE_URL ?? 'http://localhost:8080').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

// Ошибки go-api приходят как application/problem+json с машиночитаемым code.
async function request(path, { token, method = 'GET', body, signal, base = BASE_URL } = {}) {
  const headers = { Accept: 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'

  let res
  try {
    res = await fetch(`${base}${path}`, {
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
  if (data === null) {
    throw new ApiError(res.status, 'invalid_response', 'Сервер вернул ответ в неожиданном формате')
  }
  return data
}

// Тело text/event-stream → onEvent(data) на каждое событие. Комментарии `: ping` пропускаем;
// поле event дублирует data.type, поэтому читаем только data.
async function readEvents(body, onEvent) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = ''
  let trailingCR = ''
  for (;;) {
    const { value, done } = await reader.read()
    let chunk = trailingCR + (value ?? '')
    trailingCR = !done && chunk.endsWith('\r') ? '\r' : ''
    if (trailingCR) chunk = chunk.slice(0, -1)
    buf += chunk.replace(/\r\n?/g, '\n')
    let end
    while ((end = buf.indexOf('\n\n')) !== -1) {
      const block = buf.slice(0, end)
      buf = buf.slice(end + 2)
      const data = block.split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).replace(/^ /, ''))
        .join('\n')
      if (data) onEvent(JSON.parse(data))
    }
    if (done) break
  }
}

// POST /insights/{id}/ask. EventSource не умеет POST и Authorization — читаем поток через fetch.
// Ошибки до начала потока — ApiError, как у остальных запросов; после — события error и done.
async function ask(token, id, question, { signal, onEvent }) {
  let res
  try {
    res = await fetch(`${BASE_URL}/insights/${encodeURIComponent(id)}/ask`, {
      method: 'POST',
      headers: { Accept: 'text/event-stream', 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ question }),
      signal,
    })
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new ApiError(0, 'network_error', 'Сервер недоступен, попробуйте позже')
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    throw new ApiError(res.status, data?.code ?? 'http_error', data?.detail ?? data?.title ?? `Ошибка ${res.status}`)
  }
  if (!res.body || !res.headers.get('Content-Type')?.startsWith('text/event-stream')) {
    throw new ApiError(res.status, 'invalid_response', 'Сервер не вернул поток ответа')
  }
  try {
    await readEvents(res.body, onEvent)
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new ApiError(0, 'stream_broken', 'Соединение оборвалось, ответ не дошёл до конца')
  }
}

function preparationSignal(signal) {
  const deadline = AbortSignal.timeout(10000)
  return signal ? AbortSignal.any([signal, deadline]) : deadline
}

async function fetchBankPDF(token, documentId, { method, signal } = {}) {
  const response = await fetch(`${BASE_URL}/research/documents/${encodeURIComponent(documentId)}/pdf`, {
    method,
    signal,
    headers: { Accept: 'application/pdf', Authorization: `Bearer ${token}` },
  })
  if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/pdf')) {
    throw new ApiError(response.status, 'bank_pdf_unavailable', 'Оригинал PDF недоступен')
  }
  return response
}

export const api = {
  refreshModelBudget: (token) => request('/budget/refresh', { token, method: 'POST', base: '/review-api' }),
  modelBudget: (token, opts) => request('/budget', { token, signal: preparationSignal(opts?.signal), base: '/review-api' }),
  eventCorpus: (token, opts) => request('/event-corpus', { token, ...opts, base: '/review-api' }),
  refreshFeed: (token, manual = false, opts) => request('/feed/refresh', { token, signal: preparationSignal(opts?.signal), method: 'POST', body: { manual }, base: '/review-api' }),
  publicationStatus: (token, opts) => request('/status', { token, signal: preparationSignal(opts?.signal), base: '/review-api' }),
  createAnalysis: (token, body) => request('/admin/analyses', { token, method: 'POST', body }),
  analysis: (token, id, opts) => request(`/admin/analyses/${encodeURIComponent(id)}`, { token, ...opts }),
  reviewCandidates: (token, opts) => request('/candidates', { token, ...opts, base: '/review-api' }),
  eventScopeCards: (token, opts) => request('/event-scope-cards', { token, ...opts, base: '/review-api' }),
  publishedCards: (token, offset, limit, opts) => request(
    `/published-cards?${new URLSearchParams({ offset, limit })}`, { token, ...opts, base: '/review-api' },
  ),
  publishedCard: (token, id) => request(`/published-cards/${encodeURIComponent(id)}`, { token, base: '/review-api' }),
  processingJobs: (token, opts) => request('/jobs', { token, ...opts, base: '/review-api' }),
  reviewCandidate: (token, id) => request(`/candidates/${id}`, { token, base: '/review-api' }),
  approveCandidate: (token, id, body) => request(`/candidates/${id}/approve`, { token, method: 'POST', body, base: '/review-api' }),
  rejectCandidate: (token, id) => request(`/candidates/${id}/reject`, { token, method: 'POST', base: '/review-api' }),
  ask,
  checkBankPDF: (token, documentId, signal) =>
    fetchBankPDF(token, documentId, { method: 'HEAD', signal: preparationSignal(signal) }),
  bankPDF: async (token, documentId) => (await fetchBankPDF(token, documentId)).blob(),
  login: (login, password) => request('/auth/login', { method: 'POST', body: { login, password } }),
  logout: (token) => request('/auth/logout', { method: 'POST', token }),
  me: (token, opts) => request('/me', { token, ...opts }),
  groupOverview: (token, opts) => request('/group', { token, ...opts }),
  groupInsight: (token, company, id) =>
    request(`/group/companies/${encodeURIComponent(company)}/insights/${encodeURIComponent(id)}`, { token }),
  groupTrace: (token, company, id) =>
    request(`/group/companies/${encodeURIComponent(company)}/insights/${encodeURIComponent(id)}/trace`, { token }),
  companyProfile: (token, opts) => request('/company/profile', { token, ...opts }),
  insight: (token, id, opts) => request(`/insights/${encodeURIComponent(id)}`, { token, ...opts }),
  trace: (token, id, opts) => request(`/insights/${encodeURIComponent(id)}/trace`, { token, ...opts }),
  adminCompanies: (token, { query, large, limit, cursor } = {}, opts) => {
    const q = new URLSearchParams()
    if (query) q.set('query', query)
    if (large) q.set('large', 'true')
    if (limit) q.set('limit', String(limit))
    if (cursor) q.set('cursor', cursor)
    const qs = q.toString()
    return request(`/admin/companies${qs ? `?${qs}` : ''}`, { token, ...opts })
  },
  adminCompanyProfile: (token, id, opts) =>
    request(`/admin/companies/${encodeURIComponent(id)}/profile`, { token, ...opts }),
  feedback: (token, id, opts) => request(`/insights/${encodeURIComponent(id)}/feedback`, { token, ...opts }),
  saveFeedback: (token, id, body) => request(`/insights/${encodeURIComponent(id)}/feedback`, { token, method: 'PUT', body }),
  deleteFeedback: (token, id) => request(`/insights/${encodeURIComponent(id)}/feedback`, { token, method: 'DELETE' }),
  feed: (token, { limit, impact, bankView, cursor } = {}, opts) => {
    const q = new URLSearchParams()
    if (limit) q.set('limit', String(limit))
    if (impact) q.set('impact', impact)
    if (bankView) q.set('bank_view', 'true')
    if (cursor) q.set('cursor', cursor)
    const qs = q.toString()
    return request(`/feed${qs ? `?${qs}` : ''}`, { token, ...opts })
  },
}
