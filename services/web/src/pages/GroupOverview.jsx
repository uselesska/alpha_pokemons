import { Link } from 'react-router-dom'
import './GroupOverview.css'

export default function GroupOverview({ user, attention, attentionStatus }) {
  const story = user.group?.brief?.[0]
  const companyCount = user.group?.companies.length ?? user.profile?.group?.known_companies_count
  const nextStep = attention
    ? 'Проверьте, затрагивает ли событие другие компании группы.'
    : 'Откройте инсайты выбранной компании в сводке ниже.'
  const title = user.role === 'cfo' ? 'Изменения к финансовому плану группы' : 'Главное на неделю по группе'
  return (
    <section className="home-overview group-overview" aria-labelledby="group-overview-title">
      <h1 id="group-overview-title">{title}</h1>
      <div className="group-overview__grid">
        <article className="group-overview__card group-overview__story">
          <p>Главное событие</p>
          {attention ? (
            <>
              <h2>{attention.headline}</h2>
              {attention.description && <p>{attention.description}</p>}
              <Link className="home-banner-cta" to={attention.to} state={{ inApp: true }}>
                Читать новость <span aria-hidden="true">↗</span>
              </Link>
            </>
          ) : <p role="status">{attentionStatus}</p>}
        </article>
        <dl className="group-overview__stats">
          <div className="group-overview__card">
            <dt>Компании группы</dt>
            <dd>{companyCount ?? 'Нет данных'}</dd>
          </div>
          <div className="group-overview__card">
            <dt>Рекомендация по группе</dt>
            <dd className="group-overview__action">{story?.action ?? nextStep}</dd>
          </div>
        </dl>
      </div>
    </section>
  )
}
