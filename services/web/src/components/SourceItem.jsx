import { dateFormat, profileLabel, sourceTitle, sourceUrl } from '../shared/lib/insight.js'
import SourceLink from './SourceLink.jsx'

// Источник карточки или ответа чата; id элемента — цель сноски [n]. Стили — в pages/InsightPage.css.
export default function SourceItem({ source: s, n, active, id }) {
  const href = sourceUrl(s)
  const published = Date.parse(s.published_at)
  return (
    <li id={id ?? `src-${s.id}`} className={`source${active ? ' source--active' : ''}`} tabIndex={-1}>
      <span className="source__n">{n}</span>
      <div className="source__body">
        {href ? (
          <SourceLink className="source__title" href={href}>{sourceTitle(s)}</SourceLink>
        ) : (
          <p className="source__title">{sourceTitle(s)}</p>
        )}
        {(s.publisher || s.published_at || s.bank_document) && (
          <p className="source__meta">
            {s.publisher && <span>{s.publisher}</span>}
            {s.bank_document ? (
              <>
                <span>{s.bank_document.date}</span>
                <span>стр. {s.bank_document.page}</span>
              </>
            ) : Number.isFinite(published) && <span>{dateFormat.format(published)}</span>}
          </p>
        )}
        {s.excerpt && <p className="source__excerpt">{s.type === 'profile' ? profileLabel(s.title, s.excerpt) : s.excerpt}</p>}
        {s.stale && <p className="source__stale">Материал устарел — может не отражать текущую позицию</p>}
      </div>
    </li>
  )
}
