import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { Link } from 'react-router-dom'
import SourceLink from '../components/SourceLink.jsx'
import './ExecutiveDashboard.css'

const MATERIALS_SOURCE = 'https://zsrf.ru/news/strojmaterialy-sokrasaut-otstavanie'
const MATERIALS_HEADLINE = 'В России снизилось производство стройматериалов'
const REPORT_QUESTION = 'Как изменится маржа проектов при росте закупочных цен?'
const SALES = { current: 42, target: 50 }
const PROFIT = [
  { year: 2025, value: 40 },
  { year: 2026, value: 48 },
]

const TOPICS = {
  supplies: {
    title: 'Поставки материалов',
    description: 'Сверьте сроки поставок с графиком работ на ближайших объектах.',
    tasks: [
      'Проверьте, какие поставки могут задержать работы на объектах.',
      'Уточните, на какие закупки ещё не зафиксированы цены.',
      'Обсудите со снабжением резервных поставщиков для этих позиций.',
    ],
    source: MATERIALS_SOURCE,
  },
  sales: {
    title: 'Темп продаж',
    description: `Сегодня продано ${SALES.current} квартир из ${SALES.target} по плану.`,
    tasks: [
      `Уточните, какие из ближайших сделок могут закрыть оставшиеся ${SALES.target - SALES.current} продаж.`,
      'Проверьте с командой продаж, что мешает выполнить план сегодня.',
    ],
  },
  profit: {
    title: 'Влияние закупок на прибыль',
    description: REPORT_QUESTION,
    tasks: [
      'Определите долю будущих закупок по плавающей цене для каждого проекта.',
      'Пересчитайте маржу проектов при росте цен на эти материалы.',
      'Вынесите проекты с наибольшим снижением маржи в отчёт.',
    ],
    source: MATERIALS_SOURCE,
  },
}

function Arrow() {
  return <span aria-hidden="true">↗</span>
}

function Chevron() {
  return (
    <svg className="executive-agenda__chevron" width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path d="m6 3 5 5-5 5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function BarsIcon() {
  return (
    <svg className="executive-symbol" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 25h24M4 25V14h5v11m0-14h6v14m0-17V4h7v21" strokeLinecap="round" />
    </svg>
  )
}

function TruckIcon() {
  return (
    <svg className="executive-symbol" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3 20H1.5V7.5A1.5 1.5 0 0 1 3 6h14v14h-9m9-10h5l4.5 5.5V20h-3m-6.5 0h2" />
      <circle cx="5.5" cy="20.5" r="2.5" />
      <circle cx="21" cy="20.5" r="2.5" />
    </svg>
  )
}

function CeoOverview({ onOpen }) {
  const completion = Math.round(SALES.current / SALES.target * 100)

  return (
    <div className="executive-metrics executive-metrics--ceo">
      <article className="executive-metric executive-metric--attention">
        <p className="executive-metric__label">Что требует внимания</p>
        <h2>Проверить поставки на ближайшие объекты</h2>
        <p className="executive-metric__description">Сверьте сроки поставок с графиком работ</p>
        <button className="executive-cta executive-cta--violet" type="button" onClick={() => onOpen('supplies')}>
          Разобрать событие <Arrow />
        </button>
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

function ProfitChart() {
  // Общая шкала от нуля сохраняет пропорцию между обоими значениями.
  const maxProfit = Math.max(...PROFIT.map(({ value }) => value))
  const summary = PROFIT.map(({ year, value }) => `${value} млн рублей в ${year} году`).join(' и ')

  return (
    <figure className="executive-chart" role="img" aria-label={`Чистая прибыль в третьем квартале: ${summary}`}>
      {PROFIT.map(({ year, value }) => (
        <div className="executive-chart__column" key={year} aria-hidden="true">
          <div className="executive-chart__plot">
            <div className="executive-chart__bar" style={{ height: `${value / maxProfit * 100}%` }}>
              <strong>{value} млн ₽</strong>
            </div>
          </div>
          <span>III кв. {year}</span>
        </div>
      ))}
    </figure>
  )
}

function OwnerOverview() {
  const [previous, current] = PROFIT
  const growth = Math.round((current.value / previous.value - 1) * 100)

  return (
    <div className="executive-metrics executive-metrics--owner">
      <article className="executive-metric executive-metric--profit">
        <h2 className="executive-metric__label">Чистая прибыль</h2>
        <div className="executive-profit">
          <div>
            <p className="executive-metric__value">{current.value} млн ₽</p>
            <p className="executive-metric__growth">+{growth}% за год</p>
            <p className="executive-metric__description">III квартал {current.year}</p>
          </div>
          <ProfitChart />
        </div>
      </article>
      <article className="executive-metric executive-metric--margin">
        <h2 className="executive-metric__label">Чистая рентабельность</h2>
        <p className="executive-metric__value">12%</p>
        <p className="executive-metric__description">Год назад — 15%</p>
      </article>
      <article className="executive-metric executive-metric--debt">
        <h2 className="executive-metric__label">Обязательства</h2>
        <p className="executive-metric__value">180 млн ₽</p>
        <p className="executive-metric__description">25 млн ₽ к погашению за 90 дней</p>
      </article>
    </div>
  )
}

function CeoBriefing({ onOpen }) {
  return (
    <section className="executive-section" aria-labelledby="briefing-title">
      <h2 id="briefing-title">К планёрке</h2>
      <div className="executive-briefing">
        <article className="executive-panel executive-risk">
          <span className="executive-risk__tag">Риск</span>
          <h3>{MATERIALS_HEADLINE}</h3>
          <p>Вопрос снабжению: на каких объектах ещё не зафиксированы цены?</p>
          <SourceLink href={MATERIALS_SOURCE} className="executive-source">Открыть источник</SourceLink>
        </article>
        <article className="executive-panel executive-agenda">
          <h3>Повестка</h3>
          <button type="button" onClick={() => onOpen('supplies')}>
            <TruckIcon />
            Поставки материалов
            <Chevron />
          </button>
          <button type="button" onClick={() => onOpen('sales')}>
            <BarsIcon />
            Темп продаж
            <Chevron />
          </button>
        </article>
      </div>
    </section>
  )
}

function OwnerBriefing({ onOpen }) {
  return (
    <section className="executive-section" aria-labelledby="impact-title">
      <h2 id="impact-title">Что может повлиять на прибыль</h2>
      <div className="executive-briefing executive-briefing--owner">
        <article className="executive-panel executive-risk executive-risk--owner">
          <div className="executive-risk__heading">
            <span className="executive-risk__tag">Риск</span>
            <h3>{MATERIALS_HEADLINE}</h3>
          </div>
          <p>Какая доля будущих закупок остаётся по плавающей цене?</p>
          <button className="executive-cta" type="button" onClick={() => onOpen('profit')}>
            Разобрать влияние <Arrow />
          </button>
          <img className="executive-risk__art" src="/assets/cabinet/construction-materials.webp" alt="" width="540" height="360" />
        </article>
        <article className="executive-panel executive-question">
          <div className="executive-question__heading">
            <h3>Вопрос к отчёту</h3>
            <span><BarsIcon /></span>
          </div>
          <p>{REPORT_QUESTION}</p>
        </article>
      </div>
    </section>
  )
}

export default function ExecutiveDashboard({ role, children, liveBrief }) {
  const dialog = useRef(null)
  const [topic, setTopic] = useState('supplies')
  const details = TOPICS[topic]
  const owner = role === 'owner'

  const open = (nextTopic) => {
    flushSync(() => setTopic(nextTopic))
    dialog.current.showModal()
  }

  return (
    <main className="content executive-dashboard">
      {children}
      <div className="executive-heading">
        <h1>{owner ? 'Итоги квартала' : 'Главное на неделю'}</h1>
        {!liveBrief && <span title="Пример для строительного бизнеса">Демонстрационные данные</span>}
      </div>
      {liveBrief ?? (
        <>
          {owner ? <OwnerOverview /> : <CeoOverview onOpen={open} />}
          {owner ? <OwnerBriefing onOpen={open} /> : <CeoBriefing onOpen={open} />}
        </>
      )}

      <dialog className="executive-dialog" ref={dialog} aria-labelledby="executive-dialog-title">
        <form method="dialog">
          <button className="executive-dialog__close" aria-label="Закрыть" type="submit">×</button>
        </form>
        <p className="executive-dialog__demo">Демонстрационный сценарий</p>
        <h2 id="executive-dialog-title">{details.title}</h2>
        <p>{details.description}</p>
        <ul>{details.tasks.map((task) => <li key={task}>{task}</li>)}</ul>
        <div className="executive-dialog__links">
          {details.source && <SourceLink href={details.source} className="executive-source">Открыть источник</SourceLink>}
          <Link to="/cabinet/insights" state={{ inApp: true }} className="executive-source">К бизнес-инсайтам <Arrow /></Link>
        </div>
      </dialog>
    </main>
  )
}
