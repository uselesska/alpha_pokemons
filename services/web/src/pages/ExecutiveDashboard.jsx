import { useState } from 'react'
import { Link } from 'react-router-dom'
import IndustryPaymentBars from '../components/IndustryPaymentBars.jsx'
import { formatRub } from '../shared/lib/money.js'
import './ExecutiveDashboard.css'

const MONTHLY_REVENUE = { actual: 42_000_000, target: 50_000_000 }
const REVENUE_GROWTH = 20

const PAYMENTS_BY_PERIOD = { 30: 2, 90: 5 }
const ACCOUNTING_CHANGES = [
  'Проверить оклады с учётом нового порога МРОТ с 1 января.',
  'Сверить реквизиты для предстоящей сдачи отчётности.',
]

// Демонстрационный снимок на 28 ноября. Денежный эффект указан в тысячах рублей.
const CFO_PLAN = [
  { days: 7, deadline: '5 декабря', name: 'Проценты по кредиту', change: 99 },
  { days: 14, change: 180 },
  { days: 18 },
  { days: 24, change: null },
  { days: 48, change: 80 },
  { days: 75, change: -55 },
]
const SIGNED_NUMBER = new Intl.NumberFormat('ru-RU', { signDisplay: 'exceptZero' })

function DemoMetrics({ id, title, caption = 'Демо-данные', controls, children }) {
  return (
    <section className="home-overview executive-overview" aria-labelledby={id}>
      <header className="executive-heading demo-metrics__heading">
        <h1 id={id}>{title}</h1>
        <span>{caption}</span>
        {controls}
      </header>
      <div className="executive-metrics demo-metrics__cards">{children}</div>
    </section>
  )
}

function DemoPeriod({ period, onChange, label }) {
  return (
    <div className="demo-metrics__period" role="group" aria-label={label}>
      {[30, 90].map((days) => (
        <button key={days} type="button" aria-pressed={period === days} onClick={() => onChange(days)}>
          {days} дней
        </button>
      ))}
    </div>
  )
}

export function CfoOverview() {
  const [period, setPeriod] = useState(30)
  const events = CFO_PLAN.filter(({ days }) => days < period)
  const estimated = events.filter(({ change }) => Number.isFinite(change))
  const estimate = estimated.reduce((total, { change }) => total + change, 0)
  const unestimated = events.filter(({ change }) => change === null).length

  return (
    <DemoMetrics
      id="cfo-title"
      title="Изменения к финансовому плану"
      caption="Демо-данные · на 28 ноября"
      controls={<DemoPeriod period={period} onChange={setPeriod} label="Горизонт плана" />}
    >
      <article className="executive-metric">
        <h2 className="executive-metric__label">Изменение выплат к плану</h2>
        <p className="executive-metric__value" aria-live="polite">{SIGNED_NUMBER.format(estimate)} тыс. ₽</p>
        <p className="executive-metric__description">Оценено · {estimated.length} из {estimated.length + unestimated} денежных событий</p>
      </article>
      <article className="executive-metric">
        <h2 className="executive-metric__label">Ближайшая открытая проверка</h2>
        <p className="executive-metric__value">{events[0].deadline}</p>
        <p className="executive-metric__description">{events[0].name}</p>
      </article>
      <article className="executive-metric">
        <h2 className="executive-metric__label">Открытые проверки</h2>
        <p className="executive-metric__value" aria-live="polite">{events.length}</p>
        <p className="executive-metric__description">Без оценки в ₽ · {unestimated}</p>
      </article>
    </DemoMetrics>
  )
}

export function AccountantOverview() {
  return (
    <DemoMetrics id="accountant-title" title="Отчётность и обязательства">
      <article className="executive-metric">
        <h2 className="executive-metric__label">Ближайший срок</h2>
        <p className="executive-metric__value">16 декабря</p>
        <p className="executive-metric__description">Через 18 дней</p>
      </article>
      <article className="executive-metric">
        <h2 className="executive-metric__label">Изменения на проверку</h2>
        <p className="executive-metric__value">{ACCOUNTING_CHANGES.length}</p>
        <details className="accountant-changes">
          <summary className="home-banner-cta">
            <span className="accountant-changes__closed">Открыть список <span aria-hidden="true">↗</span></span>
            <span className="accountant-changes__open">Свернуть список</span>
          </summary>
          <ul className="executive-metric__description">
            {ACCOUNTING_CHANGES.map((change) => <li key={change}>{change}</li>)}
          </ul>
        </details>
      </article>
      <article className="executive-metric">
        <h2 className="executive-metric__label">Новый порог МРОТ</h2>
        <p className="executive-metric__value">27 000 ₽</p>
        <p className="executive-metric__description">+3 000 ₽ · с 1 января</p>
      </article>
    </DemoMetrics>
  )
}

export function TreasurerOverview() {
  const [period, setPeriod] = useState(30)
  const metrics = [
    { label: 'Ключевая ставка', value: '17%', change: '+1 п. п.', detail: 'Действует с 1 декабря' },
    { label: 'Курс USD / RUB', value: '92,40 ₽', change: '+1,80 ₽ к плану' },
    { label: 'Платежи под влиянием', value: PAYMENTS_BY_PERIOD[period], detail: 'Ближайший — 5 декабря' },
  ]

  return (
    <DemoMetrics
      id="treasurer-title"
      title="Денежные потоки"
      controls={<DemoPeriod period={period} onChange={setPeriod} label="Период для платежей" />}
    >
      {metrics.map(({ label, value, change, detail }) => (
        <article key={label} className="executive-metric">
          <h2 className="executive-metric__label">{label}</h2>
          <div className="treasurer-overview__reading">
            <p className="executive-metric__value" aria-live={change ? undefined : 'polite'}>{value}</p>
            {change && <span className="treasurer-overview__change">{change}</span>}
          </div>
          {detail && <p className="executive-metric__description">{detail}</p>}
        </article>
      ))}
    </DemoMetrics>
  )
}

function CeoOverview({ attention, attentionStatus }) {
  const completion = Math.round(MONTHLY_REVENUE.actual / MONTHLY_REVENUE.target * 100)

  return (
    <div className="executive-metrics executive-metrics--ceo">
      <article className="executive-metric executive-metric--attention">
        <p className="executive-metric__label">Что требует внимания</p>
        {attention ? (
          <>
            <h2>{attention.headline}</h2>
            {attention.description && <p className="executive-metric__description">{attention.description}</p>}
            <Link className="home-banner-cta" to={attention.to} state={{ inApp: true }}>
              Разобрать событие <span aria-hidden="true">↗</span>
            </Link>
          </>
        ) : (
          <p className="executive-metric__description" role="status">{attentionStatus}</p>
        )}
      </article>
      <article className="executive-metric executive-metric--sales">
        <h2 className="executive-metric__label">Выполнение плана выручки</h2>
        <p className="executive-metric__value">{completion}%</p>
        <div className="executive-sales-progress">
          <progress value={MONTHLY_REVENUE.actual} max={MONTHLY_REVENUE.target} aria-label="Выполнение плана выручки" />
        </div>
        <p className="executive-metric__description">Факт — {formatRub(MONTHLY_REVENUE.actual)} из {formatRub(MONTHLY_REVENUE.target)}</p>
        <p className="executive-metric__description">За текущий месяц</p>
      </article>
      <article className="executive-metric executive-metric--team">
        <h2 className="executive-metric__label">Команда</h2>
        <p className="executive-metric__value">248</p>
        <p className="executive-metric__description">сотрудников</p>
        <p className="executive-metric__footnote">3 открытые вакансии</p>
      </article>
    </div>
  )
}

function RevenueChart({ current }) {
  const growthFactor = 1 + REVENUE_GROWTH / 100
  const previous = current / growthFactor
  const columns = [
    { year: 2025, value: previous, share: 1 / growthFactor },
    { year: 2026, value: current, share: 1 },
  ]
  const summary = `2025, расчётная выручка — ${formatRub(previous)}. 2026, выручка из профиля — ${formatRub(current)}.`

  return (
    <figure className="executive-chart" role="img" aria-label={`Годовая выручка. ${summary}`}>
      {columns.map(({ year, value, share }) => (
        <div className="executive-chart__column" key={year} aria-hidden="true">
          <div className="executive-chart__plot">
            <div className="executive-chart__bar" style={{ height: `${current === 0 ? 0 : share * 100}%` }}>
              <strong>{formatRub(value)}</strong>
            </div>
          </div>
          <span>{year}</span>
        </div>
      ))}
    </figure>
  )
}

function OwnerOverview({ profile }) {
  const revenue = profile?.scale?.annual_revenue_rub
  const buyers = profile?.counterparties?.incoming?.top_industries
  const buyerPayments = profile?.counterparties?.incoming?.total_amount_rub
  const supplierPayments = profile?.counterparties?.outgoing?.total_amount_rub

  return (
    <div className="home-overview executive-metrics executive-metrics--owner">
      <article className="executive-metric executive-metric--revenue">
        <h2 className="executive-metric__label">Годовая выручка</h2>
        {revenue == null ? (
          <p className="executive-metric__description">Нет данных о выручке в профиле.</p>
        ) : (
          <div className="executive-revenue">
            <div>
              <p className="executive-metric__value">{formatRub(revenue)}</p>
              {Number(revenue) > 0 && <p className="executive-metric__growth">+{REVENUE_GROWTH}%</p>}
            </div>
            <RevenueChart current={Number(revenue)} />
          </div>
        )}
      </article>
      <article className="executive-metric executive-metric--buyers">
        <h2 className="executive-metric__label">Покупатели</h2>
        {buyers?.length ? (
          <IndustryPaymentBars industries={buyers} />
        ) : (
          <p className="executive-metric__description">Нет данных о платежах по отраслям покупателей.</p>
        )}
      </article>
      <article className="executive-metric executive-metric--suppliers">
        <h2 className="executive-metric__label">Сумма платежей поставщикам</h2>
        {supplierPayments == null ? (
          <p className="executive-metric__description">Нет данных о платежах поставщикам.</p>
        ) : (
          <p className="executive-metric__value">{formatRub(supplierPayments)}</p>
        )}
        <h2 className="executive-metric__label executive-metric__label--secondary">Сумма платежей покупателей</h2>
        {buyerPayments == null ? (
          <p className="executive-metric__description">Нет данных о платежах покупателей.</p>
        ) : (
          <p className="executive-metric__value">{formatRub(buyerPayments)}</p>
        )}
      </article>
    </div>
  )
}

export default function ExecutiveDashboard({ role, profile, attention, attentionStatus }) {
  const owner = role === 'owner'

  return (
    <section className={owner ? 'executive-overview' : 'home-overview executive-overview'} aria-labelledby="executive-overview-title">
      <header className={owner ? 'executive-heading' : 'home-overview__heading'}>
        <h1 id="executive-overview-title">{owner ? 'Показатели бизнеса' : 'Главное на неделю'}</h1>
        {!owner && <span title="Показатели выручки и команды приведены для примера">Демонстрационные показатели</span>}
      </header>
      {owner ? <OwnerOverview profile={profile} /> : <CeoOverview attention={attention} attentionStatus={attentionStatus} />}
    </section>
  )
}
