import { okvedClassName } from '../shared/lib/okved.js'
import { formatRub } from '../shared/lib/money.js'
import './IndustryPaymentBars.css'

const percentFormat = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 1 })

export default function IndustryPaymentBars({ industries }) {
  const total = industries.reduce((sum, industry) => sum + Number(industry.amount_rub), 0)

  return (
    <ul className="exposure__bars" aria-label="Доли от суммы платежей по показанным отраслям">
      {industries.map((ind) => {
        const share = total > 0 ? Number(ind.amount_rub) / total : 0
        return (
          <li key={ind.okved_class} className="exposure__bar">
            <span className="exposure__bar-label">
              {okvedClassName(ind.okved_class) ?? 'Отрасль без названия'}
              <span className="exposure__bar-code">ОКВЭД {ind.okved_class}</span>
            </span>
            <span className="exposure__bar-track">
              <span className="exposure__bar-fill" style={{ width: `${share * 100}%` }} />
            </span>
            <span className="exposure__bar-value">
              <b>{percentFormat.format(share)}</b> {formatRub(ind.amount_rub)}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
