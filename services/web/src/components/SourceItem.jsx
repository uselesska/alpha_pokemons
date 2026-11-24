import { dateFormat, profileLabel, sourceTitle } from '../shared/lib/insight.js'

// Источник карточки или ответа чата; id элемента — цель сноски [n]. Стили — в pages/InsightPage.css.
export default function SourceItem({ source: s, n, active }) {
  return (
    <li id={`src-${s.id}`} className={`source${active ? ' source--active' : ''}`}>
      <span className="source__n">{n}</span>
      <div className="source__body">
        {s.url && !s.url.includes('.invalid/') ? (
          <a className="source__title" href={s.url} target="_blank" rel="noreferrer">{sourceTitle(s)}</a>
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
            ) : s.published_at && <span>{dateFormat.format(new Date(s.published_at))}</span>}
          </p>
        )}
        {s.excerpt && <p className="source__excerpt">{s.type === 'profile' ? profileLabel(s.title, s.excerpt) : s.excerpt}</p>}
        {s.stale && <p className="source__stale">Материал устарел — может не отражать текущую позицию</p>}
      </div>
    </li>
  )
}
