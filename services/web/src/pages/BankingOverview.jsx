import { Link } from 'react-router-dom'
import { accounts } from '../data/mock.js'
import './BankingOverview.css'

const ASSETS = '/assets/cabinet'
const TASKS = [
  { label: 'Подписать и отправить', count: 1, featured: true },
  { label: 'В работе у банка', count: 7, featured: true },
  { label: 'Отклонённые', count: 4, featured: true },
  { label: 'Черновики', count: 1 },
  { label: 'Оплатить', count: 1 },
  { label: 'Доработать', count: 0 },
  { label: 'Принять предложение', count: 3 },
]

export default function BankingOverview() {
  return (
    <section className="home-overview banking-overview" aria-labelledby="banking-overview-title">
      <header className="banking-overview__header">
        <h1 id="banking-overview-title">Счета и дела</h1>
        <span>Демо-данные</span>
      </header>
      <div className="banking-overview__grid">
        <article className="banking-overview__card banking-overview__balance">
          <h2>Сводный остаток</h2>
          <p className="banking-overview__amount">{accounts[0].balance}</p>
          <p className="banking-overview__detail">С овердрафтом · 10 800 570 344,95 ₽</p>
          <ul className="banking-overview__currencies" aria-label="Остатки в валюте">
            <li>4 000,00 CNY</li>
            <li>40 000,00 KZT</li>
          </ul>
          <div className="banking-overview__shortcuts">
            <Link to="/cabinet/accounts">
              <img src={`${ASSETS}/wallet.svg`} width="20" height="20" alt="" />
              Счета
            </Link>
            <Link to="/cabinet/payments">
              <img src={`${ASSETS}/payments.svg`} width="20" height="20" alt="" />
              Платежи
            </Link>
          </div>
        </article>
        <article className="banking-overview__card">
          <h2>Дела в работе</h2>
          <dl className="banking-overview__tasks">
            {TASKS.map(({ label, count, featured }) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd className={featured ? 'banking-overview__featured' : undefined}>{count}</dd>
              </div>
            ))}
          </dl>
        </article>
        <article className="banking-overview__card banking-overview__promo">
          <h2>Умная карта для всех</h2>
          <p className="banking-overview__detail">Кэшбэк, бонусы и удобные платежи</p>
          <img className="banking-overview__art" src={`${ASSETS}/business-card-art.png`} width="768" height="512" alt="" />
        </article>
      </div>
    </section>
  )
}
