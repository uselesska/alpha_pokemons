import { useRef } from 'react'
import { Link } from 'react-router-dom'
import SourceLink from '../components/SourceLink.jsx'
import { insightPath } from '../shared/lib/insight.js'
import './GroupOverview.css'

export default function GroupOverview({ user }) {
  const story = user.group.brief?.[0]
  const title = user.role === 'cfo' ? 'Изменения к финансовому плану группы' : 'Главное на неделю по группе'
  const details = useRef(null)
  return (
    <section className="home-overview group-overview" aria-labelledby="group-overview-title">
      <h1 id="group-overview-title">{title}</h1>
      <div className="group-overview__grid">
        <article className="group-overview__card group-overview__story">
          <p>Выбранный сюжет</p>
          <h2>{story?.headline ?? 'Групповая сводка пока недоступна'}</h2>
          {story && (
            <>
              <p>{story.impact}</p>
              <button
                className="group-overview__more"
                type="button"
                aria-haspopup="dialog"
                aria-controls="group-story-details"
                onClick={() => details.current.showModal()}
              >
                Подробнее <span aria-hidden="true">›</span>
              </button>
            </>
          )}
        </article>
        <dl className="group-overview__stats">
          <div className="group-overview__card">
            <dt>{story ? 'Юрлиц в сюжете' : 'Доступные юрлица'}</dt>
            <dd>{story ? `${story.companies.length} из ${user.group.companies.length}` : user.group.companies.length}</dd>
          </div>
          <div className="group-overview__card">
            <dt>Следующий шаг</dt>
            <dd className="group-overview__action">{story?.action ?? 'Откройте инсайты выбранной компании в сводке ниже.'}</dd>
          </div>
        </dl>
      </div>
      {story && <StoryDetails story={story} dialogRef={details} />}
    </section>
  )
}

function StoryDetails({ story, dialogRef }) {
  return (
    <dialog id="group-story-details" className="group-story-details" ref={dialogRef} aria-labelledby="group-story-title">
      <header className="group-story-details__head">
        <h2 id="group-story-title">{story.headline}</h2>
        <form method="dialog">
          <button className="btn btn--soft btn--small" type="submit">Закрыть</button>
        </form>
      </header>
      <p>{story.impact}</p>
      <p><strong>Следующий шаг</strong> · {story.action}</p>
      <div className="group-story-details__companies">
        {story.companies.map((company) => (
          <article key={company.id}>
            <h3>{company.label} <small>{company.id}</small></h3>
            <p><strong>{company.impact}</strong></p>
            <p>{company.action}</p>
            {company.limitation && <p>{company.limitation}</p>}
            {company.card_id && (
              <Link className="group-story-details__link" to={insightPath(company.card_id, company.id)} state={{ inApp: true }}>
                Карточка компании <span aria-hidden="true">↗</span>
              </Link>
            )}
          </article>
        ))}
      </div>
      <SourceLink className="group-story-details__link" href={story.source_url}>{story.source_name}</SourceLink>
    </dialog>
  )
}
