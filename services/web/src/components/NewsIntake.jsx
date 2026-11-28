import { useEffect, useState } from 'react'
import { api } from '../shared/api/client.js'

const STATUSES = { queued: 'В очереди', running: 'Анализируем…', completed: 'Анализ завершён', failed: 'Анализ не выполнен' }
const OUTCOMES = { relevant: 'Применимо к компании', not_relevant: 'Не применимо к компании', insufficient_data: 'Недостаточно данных' }

export default function NewsIntake({ token }) {
  const [company, setCompany] = useState('')
  const [search, setSearch] = useState('')
  const [results, setResults] = useState(null)
  const [revision, setRevision] = useState(0)
  const [role, setRole] = useState('cfo')
  const [mode, setMode] = useState('text')
  const [job, setJob] = useState(null)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const busy = sending || ['queued', 'running'].includes(job?.status)

  const query = search.trim()
  const matches = results?.query === query && results.revision === revision ? results : null

  useEffect(() => {
    if (query.length < 2) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])
        const page = await api.adminCompanies(token, { query, limit: 20 }, { signal })
        if (!controller.signal.aborted) setResults({ query, revision, ...page })
      } catch {
        if (!controller.signal.aborted) setResults({ query, revision, error: true })
      }
    }, 300)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [token, query, revision])

  useEffect(() => {
    if (!['queued', 'running'].includes(job?.status)) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      api.analysis(token, job.analysis_id, { signal: controller.signal }).then((result) => {
        setError(''); setJob(result)
      }).catch((err) => { if (err.name !== 'AbortError') setError('Не удалось обновить статус. Нажмите «Обновить статус».') })
    }, 2000)
    return () => { clearTimeout(timer); controller.abort() }
  }, [job, token])
  const submit = async (event) => {
    event.preventDefault()
    if (busy || !company) return
    const values = new FormData(event.currentTarget)
    const body = { company_id: company, role }
    if (mode === 'link') body.link = values.get('link').trim()
    else {
      body.title = values.get('title').trim(); body.text = values.get('text').trim()
      body.source_url = values.get('source_url').trim()
      if (values.get('published_at')) body.published_at = new Date(values.get('published_at')).toISOString()
    }
    setSending(true); setError(''); setJob(null)
    try { setJob(await api.createAnalysis(token, body)) }
    catch (err) { setError(err.message || 'Не удалось отправить новость.') }
    finally { setSending(false) }
  }
  const refresh = async () => {
    try { setJob(await api.analysis(token, job.analysis_id)); setError('') }
    catch { setError('Не удалось обновить статус. Повторите позже.') }
  }
  return <details className="news-intake">
    <summary>Добавить новость для анализа</summary>
    <p>Выберите компанию и роль. Готовый разбор можно открыть в истории обработки новостей.</p>
    <form onSubmit={submit}>
      <div className="news-intake__company">
        <label>Поиск компании
          <input type="search" placeholder="ID, ОКВЭД, отрасль или город" value={search}
            maxLength={100} disabled={busy} onChange={(e) => {
              setCompany('')
              setSearch(e.target.value)
            }} />
        </label>
        {query.length < 2 ? <p>Введите минимум два символа.</p>
          : !matches ? <p role="status">Ищем компании…</p>
          : matches.error ? <>
            <p role="alert">Не удалось найти компании.</p>
            <button type="button" className="btn btn--soft" onClick={() => setRevision((value) => value + 1)}>Повторить поиск</button>
          </>
          : !matches.items.length ? <p role="status">Компании не найдены.</p>
          : <>
            <label>Компания
              <select value={company} onChange={(e) => setCompany(e.target.value)} disabled={busy} required>
                <option value="">Выберите компанию</option>
                {matches.items.map(({ company_id: id, industry, location }) => (
                  <option key={id} value={id}>{[id, industry?.okved_name, location?.city].filter(Boolean).join(' · ')}</option>
                ))}
              </select>
            </label>
            {matches.total > matches.items.length && <p role="status">Первые {matches.items.length} из {matches.total}. Уточните запрос, если нужной компании нет в списке.</p>}
          </>}
      </div>
      <label>Роль<select value={role} onChange={(e) => setRole(e.target.value)} disabled={busy}>
        <option value="ceo">Генеральный директор</option><option value="cfo">Финансовый директор</option><option value="treasurer">Казначей</option>
      </select></label>
      <label>Источник<select value={mode} onChange={(e) => setMode(e.target.value)} disabled={busy}>
        <option value="text">Текст новости</option><option value="link">Ссылка на публикацию</option>
      </select></label>
      {mode === 'link' ? <label>Ссылка<input name="link" type="url" required disabled={busy} /></label> : <>
        <label>Заголовок<input name="title" required maxLength={500} disabled={busy} /></label>
        <label>Ссылка на источник<input name="source_url" type="url" required disabled={busy} /></label>
        <label>Дата публикации (если известна)<input name="published_at" type="datetime-local" disabled={busy} /></label>
        <label className="news-intake__text">Полный текст<textarea name="text" required maxLength={60000} rows={7} disabled={busy} /></label>
      </>}
      <button type="submit" className="btn btn--primary news-intake__submit" disabled={busy || !company}>{busy ? 'Обрабатываем…' : 'Отправить на анализ'}</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {job && <section aria-live="polite">
      <h3>{STATUSES[job.status] ?? 'Статус анализа неизвестен'}</h3>
      {job.error && <p>{job.error.message}</p>}
      {job.result && <><strong>{OUTCOMES[job.result.outcome]}</strong><p>{job.result.explanation}</p>
        {job.result.insight && <h4>{job.result.insight.headline}</h4>}
      </>}
      {error && <button type="button" className="btn btn--dark" onClick={refresh}>Обновить статус</button>}
    </section>}
  </details>
}
