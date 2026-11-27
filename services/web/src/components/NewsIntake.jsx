import { useEffect, useState } from 'react'
import { api } from '../shared/api/client.js'

const STATUSES = { queued: 'В очереди', running: 'Анализируем…', completed: 'Анализ завершён', failed: 'Анализ не выполнен' }
const OUTCOMES = { relevant: 'Применимо к компании', not_relevant: 'Не применимо к компании', insufficient_data: 'Недостаточно данных' }

export default function NewsIntake({ token }) {
  const [company, setCompany] = useState('')
  const [directory, setDirectory] = useState({ status: 'loading', companies: [] })
  const [revision, setRevision] = useState(0)
  const [role, setRole] = useState('cfo')
  const [mode, setMode] = useState('text')
  const [job, setJob] = useState(null)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const busy = sending || ['queued', 'running'].includes(job?.status)

  useEffect(() => {
    const controller = new AbortController()
    const loadCompanies = async () => {
      const companies = []
      let cursor
      try {
        do {
          const page = await api.adminCompanies(token, { limit: 100, cursor }, { signal: controller.signal })
          companies.push(...page.items)
          cursor = page.next_cursor
        } while (cursor && !controller.signal.aborted)
        if (!controller.signal.aborted) setDirectory({ status: 'ready', companies })
      } catch {
        if (!controller.signal.aborted) setDirectory({ status: 'error', companies: [] })
      }
    }
    loadCompanies()
    return () => controller.abort()
  }, [token, revision])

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
    <p>Выберите компанию и роль. Новость пройдёт анализ и автоматические проверки перед публикацией в локальном демо. Общий лимит — 72 новых запроса; повтор готового результата не расходует лимит.</p>
    {directory.status === 'error' && (
      <>
        <p role="alert">Не удалось загрузить список компаний.</p>
        <button type="button" className="btn btn--dark" onClick={() => {
          setDirectory({ status: 'loading', companies: [] })
          setRevision((value) => value + 1)
        }}>Повторить загрузку</button>
      </>
    )}
    <form onSubmit={submit}>
      <label>Компания<select value={company} onChange={(e) => setCompany(e.target.value)} disabled={busy || !directory.companies.length} required>
        <option value="">{directory.status === 'loading' ? 'Загружаем компании…'
          : directory.status === 'error' ? 'Список недоступен'
          : directory.companies.length ? 'Выберите компанию' : 'В каталоге нет компаний'}</option>
        {directory.companies.map(({ company_id: id }) => <option key={id} value={id}>{id}</option>)}
      </select></label>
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
        {job.result.insight && <><h4>{job.result.insight.headline}</h4><p>Карточка доступна в ленте выбранной компании и роли.</p></>}
      </>}
      {error && <button type="button" className="btn btn--dark" onClick={refresh}>Обновить статус</button>}
    </section>}
  </details>
}
