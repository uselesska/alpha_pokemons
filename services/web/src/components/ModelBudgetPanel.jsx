import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import './ModelBudgetPanel.css'

const rubles = new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'RUB', maximumFractionDigits: 2 })
const dateTime = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Moscow' })
const time = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'medium', timeZone: 'Europe/Moscow' })
const LABELS = { ready: 'Баланс доступен', exhausted: 'Лимит исчерпан', unlimited: 'Без лимита' }

export default function ModelBudgetPanel({ token, onSessionExpired }) {
  const [state, setState] = useState({ loading: true, data: null })
  const [revision, setRevision] = useState(0)
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function refresh() {
      try {
        const data = await api.modelBudget(token, { signal: controller.signal })
        if (controller.signal.aborted) return
        setState({ loading: false, data })
      } catch (error) {
        if (controller.signal.aborted) return
        if (error.status === 401) { expire(); return }
        // A previous amount must not look current after a failed refresh.
        setState({ loading: false, data: null })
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
    setState({ loading: true, data: null })
    setRevision((value) => value + 1)
  }

  return (
    <section className={`panel model-budget${low ? ' model-budget--low' : ''}`} aria-labelledby="model-budget-title" aria-busy={state.loading}>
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
      <div className="model-budget__footer">
        <span>{data?.checked_at ? `Проверено в ${time.format(new Date(data.checked_at))} МСК` : 'Обновляется раз в минуту'}</span>
        <button type="button" className="btn btn--soft btn--small" onClick={reload} disabled={state.loading}>Обновить</button>
      </div>
    </section>
  )
}
