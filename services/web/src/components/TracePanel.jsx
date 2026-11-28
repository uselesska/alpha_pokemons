import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import { STAGE_NAMES, stepName, stepSummary } from '../shared/lib/agent.js'
import { evidenceText, profileLabel, sourceTitle } from '../shared/lib/insight.js'
import './TracePanel.css'

const STATUS = {
  completed: { label: 'Готово', mod: 'ok' },
  running: { label: 'Идёт', mod: 'running' },
  failed: { label: 'Ошибка', mod: 'error' },
}
const OUTCOME = {
  relevant: 'Событие значимо для компании',
  not_relevant: 'Событие не значимо для компании',
  insufficient_data: 'Данных для вывода не хватило',
}
const STEP_STATUS = { ok: 'выполнен', error: 'ошибка', skipped: 'пропущен' }

const numberFormat = new Intl.NumberFormat('ru-RU')
const rubFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 })

function duration(ms) {
  if (ms == null) return null
  if (ms < 1000) return `${ms} мс`
  return `${(ms / 1000).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} с`
}

// Трассу грузим при первом открытии панели — большинство пользователей её не открывает.
function useTrace(user, insightId, open, onSessionExpired) {
  const [attempt, setAttempt] = useState(0)
  const key = `${user.token}:${insightId}:${attempt}`
  const [state, setState] = useState({ key: null })
  const expire = useEffectEvent(onSessionExpired)
  const settled = state.key === key && (state.status === 'ready' || state.status === 'missing')

  useEffect(() => {
    if (!open || settled) return
    const ctrl = new AbortController()
    api.trace(user.token, insightId, { signal: ctrl.signal })
      .then((trace) => {
        if (!ctrl.signal.aborted) setState({ key, status: 'ready', trace })
      })
      .catch((err) => {
        if (ctrl.signal.aborted) return
        if (err.status === 401) {
          expire()
          return
        }
        setState({ key, status: err.status === 404 ? 'missing' : 'error' })
      })
    return () => ctrl.abort()
  }, [open, settled, key, user.token, insightId])

  return {
    ...(state.key === key ? state : { status: 'loading' }),
    retry: () => setAttempt((value) => value + 1),
  }
}

function Stat({ label, value }) {
  return (
    <div className="trace-stat">
      <dt className="trace-stat__label">{label}</dt>
      <dd className="trace-stat__value">{value}</dd>
    </div>
  )
}

function Step({ step, sources, sourceIndex, featureLabels, onSource }) {
  return (
    <li className={`trace-step trace-step--${step.stage} trace-step--${step.status}`}>
      <span className="trace-step__dot" aria-hidden="true">{step.seq}</span>
      <div className="trace-step__body">
        <div className="trace-step__head">
          <span className="trace-step__stage">{STAGE_NAMES[step.stage] ?? 'Шаг'}</span>
          <p className="trace-step__name">{stepName(step)}</p>
        </div>
        {step.summary && step.stage !== 'plan' && <p className="trace-step__summary">{stepSummary(step)}</p>}

        {step.source_ids.length > 0 && (
          <ul className="trace-step__refs">
            {step.source_ids.map((sid) => {
              const source = sources.get(sid)
              const title = source ? sourceTitle(source) : 'Источник'
              return (
                <li key={sid}>
                  {sourceIndex.has(sid) ? (
                    <button type="button" className="trace-ref" onClick={() => onSource(sid)}>
                      <span className="trace-ref__n">{sourceIndex.get(sid)}</span>
                      {title}
                    </button>
                  ) : (
                    <span className="trace-ref trace-ref--static">{title}</span>
                  )}
                </li>
              )
            })}
          </ul>
        )}
        {step.feature_refs.length > 0 && (
          <ul className="trace-step__refs">
            {step.feature_refs.map((ref) => (
              <li key={ref}><span className="trace-feature">{featureLabels.get(ref) ?? profileLabel(ref)}</span></li>
            ))}
          </ul>
        )}

        {(step.model || step.duration_ms != null || step.status !== 'ok') && (
          <p className="trace-step__meta">
            {step.status !== 'ok' && <span>Шаг {STEP_STATUS[step.status]}</span>}
            {step.model && <span>Модель {step.model}</span>}
            {step.duration_ms != null && <span>{duration(step.duration_ms)}</span>}
          </p>
        )}
      </div>
    </li>
  )
}

function TraceBody({ trace, sourceIndex, onSource }) {
  const sources = new Map(trace.sources.map((s) => [s.id, s]))
  const featureLabels = new Map(trace.features.map((f) => [f.ref, profileLabel(f.ref, f.label)]))
  const status = STATUS[trace.status] ?? STATUS.completed
  const tokens = trace.usage.prompt_tokens + trace.usage.completion_tokens
  const totalMs = trace.finished_at ? new Date(trace.finished_at) - new Date(trace.started_at) : null

  return (
    <>
      <div className="trace-summary">
        <div className="trace-summary__line">
          <span className={`trace-badge trace-badge--${status.mod}`}>{status.label}</span>
          {trace.outcome && <span className="trace-summary__outcome">{OUTCOME[trace.outcome]}</span>}
        </div>
        {trace.data_source === 'demo_fixture' && (
          <p className="trace-summary__demo">Демо-трасса: собрана из карточки-фикстуры, без вызова модели.</p>
        )}
        <dl className="trace-stats">
          <Stat label="Шагов" value={trace.steps.length} />
          <Stat label="Проверок критиком" value={trace.critic_iterations} />
          <Stat label="Токенов" value={numberFormat.format(tokens)} />
          <Stat label="Время" value={duration(totalMs) ?? '—'} />
          {trace.usage.cost_rub != null && <Stat label="Стоимость" value={`${rubFormat.format(trace.usage.cost_rub)} ₽`} />}
        </dl>
      </div>

      {trace.plan.length > 0 && (
        <section className="trace-section">
          <h3 className="trace-section__title">План агента</h3>
          <ol className="trace-plan">
            {trace.plan.map((p, i) => <li key={i}>{evidenceText(p)}</li>)}
          </ol>
        </section>
      )}

      <section className="trace-section">
        <h3 className="trace-section__title">Шаги</h3>
        {trace.steps.length === 0 ? <p>Подробности шагов недоступны для этой карточки.</p> : <ol className="trace-steps">
          {trace.steps.map((s) => (
            <Step
              key={s.seq}
              step={s}
              sources={sources}
              sourceIndex={sourceIndex}
              featureLabels={featureLabels}
              onSource={onSource}
            />
          ))}
        </ol>}
      </section>

      {trace.features.length > 0 && (
        <section className="trace-section">
          <h3 className="trace-section__title">Признаки компании, повлиявшие на вывод</h3>
          <ul className="trace-weights">
            {trace.features.map((f) => (
              <li key={f.ref} className="trace-weight">
                <span className="trace-weight__label">{featureLabels.get(f.ref)}</span>
                {f.weight != null && (
                  <>
                    <span className="trace-weight__track">
                      <span className="trace-weight__fill" style={{ width: `${f.weight * 100}%` }} />
                    </span>
                    <span className="trace-weight__value">{Math.round(f.weight * 100)}%</span>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

const STATUS_TEXT = {
  loading: 'Загружаем трассу…',
  missing: 'Трассы для этой карточки нет.',
  error: 'Не удалось загрузить трассу. Попробуйте ещё раз позже.',
}

// Панель «Как получен вывод» (критерий 12): план, шаги агента с источниками и признаками, критик, расход.
export default function TracePanel({ user, insightId, open, onClose, sourceIndex, onSource, onSessionExpired }) {
  const state = useTrace(user, insightId, open, onSessionExpired)

  useEffect(() => {
    if (!open) return
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  return (
    <>
      <div className="trace-overlay" onClick={onClose} />
      <aside className="trace-panel" role="dialog" aria-label="Как получен вывод">
        <header className="trace-panel__head">
          <div>
            <h2 className="trace-panel__title">Как получен вывод</h2>
            <p className="trace-panel__subtitle">Что делал агент, на какие источники и признаки опирался</p>
          </div>
          <button type="button" className="trace-panel__close" aria-label="Закрыть" onClick={onClose}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </button>
        </header>
        <div className="trace-panel__scroll">
          {state.status === 'ready'
            ? <TraceBody trace={state.trace} sourceIndex={sourceIndex} onSource={onSource} />
            : <p className="trace-panel__status" role="status">{STATUS_TEXT[state.status]}</p>}
          {state.status === 'error' && (
            <button type="button" className="btn btn--dark" onClick={state.retry}>Повторить загрузку</button>
          )}
        </div>
      </aside>
    </>
  )
}
