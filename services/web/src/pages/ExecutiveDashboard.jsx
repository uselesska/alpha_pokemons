import { Link } from 'react-router-dom'
import IndustryPaymentBars from '../components/IndustryPaymentBars.jsx'
import { formatRub } from '../shared/lib/money.js'
import './ExecutiveDashboard.css'

const SALES = { current: 42, target: 50 }
const REVENUE_GROWTH = 20

function CeoOverview({ attention, attentionStatus }) {
  const completion = Math.round(SALES.current / SALES.target * 100)

  return (
    <div className="home-overview executive-metrics executive-metrics--ceo">
      <article className="executive-metric executive-metric--attention">
        <p className="executive-metric__label">Что требует внимания</p>
        {attention ? (
          <>
            <h2>{attention.headline}</h2>
            {attention.description && <p className="executive-metric__description">{attention.description}</p>}
            <Link className="executive-cta" to={attention.to} state={{ inApp: true }}>
              Разобрать событие <span aria-hidden="true">↗</span>
            </Link>
          </>
        ) : (
          <p className="executive-metric__description" role="status">{attentionStatus}</p>
        )}
      </article>
      <article className="executive-metric executive-metric--sales">
        <h2 className="executive-metric__label">Продажи квартир</h2>
        <p className="executive-metric__value">{SALES.current} из {SALES.target}</p>
        <div className="executive-sales-progress">
          <progress value={SALES.current} max={SALES.target} aria-label="Выполнение плана продаж" />
          <strong>{completion}%</strong>
        </div>
        <p className="executive-metric__description">План на сегодня</p>
      </article>
      <article className="executive-metric executive-metric--team">
        <h2 className="executive-metric__label">Команда</h2>
        <p className="executive-metric__value">248</p>
        <p className="executive-metric__description">сотрудников</p>
        <p className="executive-metric__footnote">Открыты 3 вакансии прорабов</p>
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

export default function ExecutiveDashboard({ role, profile, attention, attentionStatus, children }) {
  const owner = role === 'owner'

  return (
    <>
      <section className="executive-overview" aria-labelledby="executive-overview-title">
        <div className="executive-heading">
          <h1 id="executive-overview-title">{owner ? 'Показатели бизнеса' : 'Главное на неделю'}</h1>
          {!owner && <span title="Показатели продаж и команды приведены для примера">Демонстрационные показатели</span>}
        </div>
        {owner ? <OwnerOverview profile={profile} /> : <CeoOverview attention={attention} attentionStatus={attentionStatus} />}
      </section>
      {children}
    </>
  )
}
