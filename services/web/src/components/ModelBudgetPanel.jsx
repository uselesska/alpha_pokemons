import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { api } from '../shared/api/client.js'
import './ModelBudgetPanel.css'

const rubles = new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'RUB', maximumFractionDigits: 2 })
const dateTime = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Moscow' })
const LABELS = { ready: 'Баланс доступен', exhausted: 'Лимит исчерпан', unlimited: 'Без лимита' }

export default function ModelBudgetPanel({ token, onSessionExpired }) {
  const [state, setState] = useState({ loading: true, data: null })
  const [revision, setRevision] = useState(0)
  const [paidPending, setPaidPending] = useState(false)
  const [paidError, setPaidError] = useState('')
  const paidGeneration = useRef(0)
  const paidInFlight = useRef(false)
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function refresh() {
      const generation = paidGeneration.current
      const canApply = () => !controller.signal.aborted && !paidInFlight.current && generation === paidGeneration.current
      try {
        const data = await api.modelBudget(token, { signal: controller.signal })
        if (canApply()) {
          setState((previous) => ({
            loading: false,
            data: data.checked_at ? data : previous.data?.checked_at ? previous.data : data,
          }))
        }
      } catch (error) {
        if (controller.signal.aborted) return
        if (error.status === 401) { expire(); return }
        if (canApply()) setState((previous) => ({ ...previous, loading: false }))
      }
      timer = setTimeout(refresh, 60000)
    }
    void refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [token, revision])

  const data = state.data
  const available = data && ['ready', 'exhausted', 'unlimited'].includes(data.state)
  const spentPercent = available && data.limit_rub > 0 ? Math.min(100, data.spent_rub / data.limit_rub * 100) : 0
  const low = data?.state === 'exhausted' || (data?.state === 'ready' && spentPercent >= 90)
  const reload = () => {
    setState((previous) => ({ ...previous, loading: true }))
    setRevision((value) => value + 1)
  }

  const refreshPaid = async () => {
    if (paidInFlight.current) return
    paidInFlight.current = true
    paidGeneration.current += 1
    setPaidPending(true)
    setPaidError('')
    try {
      const data = await api.refreshModelBudget(token)
      setState({ loading: false, data })
    } catch (error) {
      if (error.status === 401) onSessionExpired()
      else if (error.status === 429) setPaidError('Платный запрос доступен раз в минуту. Попробуйте позже.')
      else setPaidError('Шлюз не вернул баланс. Попробуйте позже.')
    } finally {
      paidInFlight.current = false
      setPaidPending(false)
    }
  }

  return (
    <section className={`panel model-budget${low ? ' model-budget--low' : ''}`} aria-labelledby="model-budget-title" aria-busy={state.loading || paidPending}>
      <div className="model-budget__header">
        <span className="model-budget__icon" aria-hidden="true">₽</span>
        <div>
          <h2 id="model-budget-title" className="panel__title">Бюджет моделей</h2>
          <p className="model-budget__subtitle">Общий ключ команды</p>
        </div>
      </div>
      <div aria-live="polite">
        <p className="model-budget__label">Осталось на модели</p>
        <p className="model-budget__amount">
          {state.loading ? 'Загружаем…' : available ? (data.state === 'unlimited' ? 'Без лимита' : rubles.format(data.remaining_rub)) : 'Нет данных'}
        </p>
        {available ? (
          <>
            <p className={`model-budget__status${low ? ' model-budget__status--low' : ''}`}>
              {low && data.state !== 'exhausted' ? 'Осталось меньше 10% бюджета' : LABELS[data.state]}
            </p>
            {data.limit_rub > 0 && <progress className="model-budget__progress" value={spentPercent} max="100" aria-label="Израсходованная доля бюджета" />}
            <dl className="model-budget__details">
              <div><dt>Потрачено</dt><dd>{rubles.format(data.spent_rub)}</dd></div>
              <div><dt>Лимит периода</dt><dd>{data.limit_rub == null ? 'Без лимита' : rubles.format(data.limit_rub)}</dd></div>
              {data.reset_at && <div><dt>Обновление лимита</dt><dd>{dateTime.format(new Date(data.reset_at))} МСК</dd></div>}
            </dl>
          </>
        ) : !state.loading && (
          <p className="model-budget__message" role="status">
            {data?.state === 'not_configured'
              ? 'Подключение к моделям ещё не настроено.'
              : 'Не удалось получить баланс у шлюза. Повторите обновление позже.'}
          </p>
        )}
      </div>
      <p className="model-budget__note">По данным LLM-шлюза. Бюджет общий для всех моделей, чата и обработки новостей.</p>
      {paidError && <p className="model-budget__message" role="status">{paidError}</p>}
      <div className="model-budget__footer">
        <span>{data?.checked_at ? `Проверено ${dateTime.format(new Date(data.checked_at))} МСК` : 'Баланс ещё не получен'}</span>
        <button type="button" className="btn btn--soft btn--small" onClick={reload} disabled={state.loading || paidPending}>Проверить без расхода</button>
        <button type="button" className="btn btn--soft btn--small" onClick={refreshPaid} disabled={state.loading || paidPending || data?.state === 'not_configured'}>
          {paidPending ? 'Обновляем баланс…' : 'Обновить баланс (платно)'}
        </button>
      </div>
    </section>
  )
}
