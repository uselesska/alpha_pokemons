import { useEffect, useEffectEvent, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../shared/api/client.js'
import { ROLE_LABELS } from '../data/mock.js'
import { InsightBody } from './InsightPage.jsx'
import './NewsCheckPages.css'

// Проверка новости администратором (критерий 5): любая свежая новость → карточка для выбранной компании и роли.
// POST /admin/analyses ставит задачу в очередь, GET /admin/analyses/{id} — её состояние и результат.

const ROLES = ['cfo', 'owner', 'ceo', 'treasurer', 'chief_accountant']
const POLL_MS = 2000
const RETRY_POLL_MS = 4000
const LIMITS = { link: 4096, title: 500, text: 60000 }

const timeFormat = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit',
})

function BackLink({ to, children }) {
  return (
    <Link className="page-back" to={to}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M15 5l-7 7 7 7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {children}
    </Link>
  )
}

// Одна строка о компании — чтобы было видно, для кого проверяем.
function useCompanyLine(user, companyId) {
  const [line, setLine] = useState(null)
  useEffect(() => {
    const ctrl = new AbortController()
    api.adminCompanyProfile(user.token, companyId, { signal: ctrl.signal })
      .then((p) => setLine([p.industry.okved_name, p.location.region].filter(Boolean).join(', ')))
      .catch(() => {})
    return () => ctrl.abort()
  }, [user.token, companyId])
  return line
}

function Choice({ options, value, onChange, label }) {
  return (
    <div className="check-choice" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={o.id === value}
          className={`btn btn--light btn--small check-choice__item${o.id === value ? ' check-choice__item--on' : ''}`}
          onClick={() => onChange(o.id)}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function NewsCheckFormPage({ user, onSessionExpired }) {
  const { companyId } = useParams()
  const navigate = useNavigate()
  const companyLine = useCompanyLine(user, companyId)
  const [mode, setMode] = useState('link')
  const [role, setRole] = useState('cfo')
  const [link, setLink] = useState('')
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)

  const ready = mode === 'link' ? link.trim() : title.trim() && text.trim()

  const submit = async (e) => {
    e.preventDefault()
    if (!ready || pending) return
    if (mode === 'link' && !/^https?:\/\//i.test(link.trim())) {
      setError('Нужна ссылка, начинающаяся с http:// или https://')
      return
    }
    setPending(true)
    setError(null)
    const body = mode === 'link'
      ? { company_id: companyId, role, link: link.trim() }
      : { company_id: companyId, role, title: title.trim(), text: text.trim() }
    try {
      const analysis = await api.createAnalysis(user.token, body)
      navigate(`/cabinet/analyses/${analysis.analysis_id}`, { state: { inApp: true } })
    } catch (err) {
      if (err.status === 401) {
        onSessionExpired()
        return
      }
      setError(err.message)
      setPending(false)
    }
  }

  return (
    <main className="content check">
      <BackLink to={`/cabinet/companies/${companyId}`}>К компании</BackLink>
      <h1 className="page-title">Проверить новость</h1>
      <p className="page-lead">
        Агент разберёт новость с профилем компании {companyId}
        {companyLine && <> ({companyLine})</>} и для выбранной роли. Если карточка пройдёт
        автоматические проверки, она появится в ленте этой компании и роли.
      </p>

      <form className="check-form" onSubmit={submit}>
        <fieldset className="check-form__group">
          <legend className="check-form__label">Новость</legend>
          <Choice
            label="Как передать новость"
            value={mode}
            onChange={(m) => { setMode(m); setError(null) }}
            options={[{ id: 'link', label: 'Ссылкой' }, { id: 'text', label: 'Текстом' }]}
          />
          {mode === 'link' ? (
            <input
              className="check-form__input"
              type="url"
              inputMode="url"
              maxLength={LIMITS.link}
              placeholder="https://… ссылка на новость"
              aria-label="Ссылка на новость"
              value={link}
              onChange={(e) => setLink(e.target.value)}
            />
          ) : (
            <>
              <input
                className="check-form__input"
                maxLength={LIMITS.title}
                placeholder="Заголовок"
                aria-label="Заголовок новости"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
              <textarea
                className="check-form__input check-form__text"
                rows={8}
                maxLength={LIMITS.text}
                placeholder="Текст новости целиком"
                aria-label="Текст новости"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </>
          )}
        </fieldset>

        <fieldset className="check-form__group">
          <legend className="check-form__label">Для кого разбирать</legend>
          <Choice
            label="Роль получателя"
            value={role}
            onChange={setRole}
            options={ROLES.map((r) => ({ id: r, label: ROLE_LABELS[r] }))}
          />
        </fieldset>

        {error && <p className="check-form__error" role="alert">{error}</p>}
        <button type="submit" className="btn btn--primary check-form__submit" disabled={!ready || pending}>
          {pending ? 'Отправляем…' : 'Проверить новость'}
        </button>
      </form>
    </main>
  )
}

// Повторяем только запрос статуса: задача анализа создаётся один раз.
function useAnalysis(user, analysisId, onSessionExpired) {
  const key = `${user.token}:${analysisId}`
  const [state, setState] = useState({ key: null })
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    let timer
    const ctrl = new AbortController()
    const poll = () => {
      api.analysis(user.token, analysisId, { signal: ctrl.signal })
        .then((analysis) => {
          if (ctrl.signal.aborted) return
          setState({ key, status: 'ready', analysis })
          if (analysis.status === 'queued' || analysis.status === 'running') timer = setTimeout(poll, POLL_MS)
        })
        .catch((err) => {
          if (ctrl.signal.aborted) return
          if (err.status === 401) {
            expire()
            return
          }
          if (err.status === 0 || err.status === 429 || err.status >= 500) {
            setState((previous) => previous.key === key && previous.analysis
              ? { ...previous, retrying: true }
              : { key, status: 'retrying' })
            timer = setTimeout(poll, RETRY_POLL_MS)
            return
          }
          setState({ key, status: err.status === 404 ? 'missing' : 'error' })
        })
    }
    poll()
    return () => {
      clearTimeout(timer)
      ctrl.abort()
    }
  }, [key, user.token, analysisId])

  return state.key === key ? state : { status: 'loading' }
}

const STEPS = [
  { id: 'queued', label: 'В очереди' },
  { id: 'running', label: 'Агент разбирает новость' },
  { id: 'done', label: 'Результат' },
]

function Progress({ status }) {
  const current = status === 'completed' || status === 'failed' ? 2 : status === 'running' ? 1 : 0
  return (
    <ol className="check-steps">
      {STEPS.map((s, i) => {
        const label = i === 2 && status === 'failed' ? 'Не удалось' : i === 2 && status === 'completed' ? 'Готово' : s.label
        const mod = i < current ? 'done' : i > current ? 'todo' : status === 'failed' ? 'failed' : status === 'completed' ? 'done' : 'now'
        return (
          <li key={s.id} className={`check-step check-step--${mod}`} aria-current={i === current ? 'step' : undefined}>
            <span className="check-step__dot" aria-hidden="true">{mod === 'done' ? '✓' : mod === 'failed' ? '!' : i + 1}</span>
            {label}
          </li>
        )
      })}
    </ol>
  )
}

const OUTCOME = {
  relevant: { title: 'Событие значимо для компании', mod: 'relevant' },
  not_relevant: { title: 'Событие не значимо для компании', mod: 'neutral' },
  insufficient_data: { title: 'Данных для вывода не хватило', mod: 'warning' },
}

const ERROR_HINTS = {
  ai_not_implemented: 'AI-сервис ещё не подключён к проверке новостей — сама форма и очередь работают.',
  quota_exceeded: 'Дневной лимит токенов исчерпан, новый появится после полуночи по Москве.',
}

export function NewsCheckResultPage({ user, onSessionExpired }) {
  const { analysisId } = useParams()
  const { status, analysis, retrying } = useAnalysis(user, analysisId, onSessionExpired)
  const retryMessage = 'Не удалось обновить статус проверки. Запрос повторится автоматически.'

  if (status !== 'ready') {
    return (
      <main className="content check">
        <BackLink to="/cabinet/companies">К компаниям</BackLink>
        <p className="insights__empty" role="status">
          {status === 'loading' && 'Загружаем проверку…'}
          {status === 'retrying' && retryMessage}
          {status === 'missing' && 'Такой проверки нет. Запустите новую из профиля компании.'}
          {status === 'error' && 'Не удалось загрузить проверку. Обновите страницу.'}
        </p>
      </main>
    )
  }

  const { company_id: companyId, result, error } = analysis
  const outcome = result && OUTCOME[result.outcome]

  return (
    <main className="content check check--result">
      <BackLink to={`/cabinet/companies/${companyId}`}>К компании</BackLink>
      <h1 className="page-title">Проверка новости</h1>
      <p className="check-meta">
        <span>Компания {companyId}</span>
        <span>{ROLE_LABELS[analysis.role] ?? analysis.role}</span>
        <span>Запущена {timeFormat.format(new Date(analysis.created_at))}</span>
      </p>

      <Progress status={analysis.status} />
      {retrying && <p className="insights__empty" role="status">{retryMessage}</p>}

      {analysis.status === 'failed' && (
        <section className="check-outcome check-outcome--failed">
          <h2 className="check-outcome__title">Проверка не удалась</h2>
          <p className="check-outcome__text">{error?.message ?? 'Причина неизвестна.'}</p>
          {ERROR_HINTS[error?.code] && <p className="check-outcome__hint">{ERROR_HINTS[error.code]}</p>}
          <Link className="btn btn--dark btn--small check-outcome__action" to={`/cabinet/companies/${companyId}/check`}>
            Проверить другую новость
          </Link>
        </section>
      )}

      {outcome && (
        <section className={`check-outcome check-outcome--${outcome.mod}`}>
          <h2 className="check-outcome__title">{outcome.title}</h2>
          <p className="check-outcome__text">{result.explanation}</p>
          {!result.insight && (
            <Link className="btn btn--dark btn--small check-outcome__action" to={`/cabinet/companies/${companyId}/check`}>
              Проверить другую новость
            </Link>
          )}
        </section>
      )}

      {result?.insight && (
        <>
          <p className="check-preview-note">Карточка опубликована в ленте компании {companyId} для роли «{ROLE_LABELS[analysis.role] ?? analysis.role}».</p>
          <InsightBody user={user} insight={result.insight} onSessionExpired={onSessionExpired} preview />
        </>
      )}
    </main>
  )
}
