import { useId, useState } from 'react'
import BankDocumentDetails from './BankDocumentDetails.jsx'
import { evidenceText, insightTextKey, sourceTitle } from '../shared/lib/insight.js'

// Утверждение карточки или ответа чата. Стили — в pages/InsightPage.css.
// Метка происхождения — критерий 3 кейса: факт, позиция банка и вывод модели видны раздельно.
const KIND = {
  fact: { label: 'Факт', mod: 'fact' },
  alfa_view: { label: 'Позиция Альфа-Банка', mod: 'alfa' },
  ai_inference: { label: 'Вывод ИИ', mod: 'ai' },
}

function AiClaimKind({ label }) {
  const noticeId = useId()
  const [dismissed, setDismissed] = useState(false)
  return (
    <span className="claim-ai-kind" data-dismissed={dismissed} onPointerEnter={() => setDismissed(false)}>
      <span
        className="claim-kind claim-kind--ai"
        tabIndex={0}
        aria-describedby={noticeId}
        onFocus={() => setDismissed(false)}
        onKeyDown={(event) => {
          if (event.key === 'Escape') setDismissed(true)
        }}
      >
        {label}
      </span>
      <span className="claim__notice" id={noticeId} role="tooltip">Не является позицией Альфа-Банка</span>
    </span>
  )
}

export default function Claim({ claim, sourceIndex, onSource, sourcesById, token, position, omitText = false, hideOrigin = false, inlineOrigin = false, children }) {
  const bankSources = claim.source_ids
    .map((id) => sourcesById?.get(id))
    .filter((source) => source?.type === 'alfa' && source.bank_document)
  const bankIds = new Set(bankSources.map((source) => source.id))
  const claimText = evidenceText(claim.text)
  const citationRepeatsClaim = ({ source_id, quote }) => sourceIndex.has(source_id)
    && claim.source_ids.includes(source_id)
    && insightTextKey(evidenceText(quote)) === insightTextKey(claimText)
  const citations = claim.citations?.filter((citation) =>
    !bankIds.has(citation.source_id) && !citationRepeatsClaim(citation),
  ) ?? []
  const otherSources = claim.source_ids
    .map((id) => sourcesById?.get(id))
    .filter((source) => source && !bankIds.has(source.id))
  const kind = KIND[claim.kind] ?? KIND.ai_inference
  const label = `${position ? `${position}. ` : ''}${kind.label}`
  const origin = hideOrigin ? null : kind.mod === 'ai'
    ? <AiClaimKind label={label} />
    : <span className={`claim-kind claim-kind--${kind.mod}`}>{label}</span>
  const showText = !omitText || claim.source_ids.some((id) => sourceIndex.has(id))
  return (
    <li className={`claim claim--${kind.mod}`}>
      {origin && (!inlineOrigin || !showText) && <div className="claim__origin">{origin}</div>}
      {showText && <p className="claim__text">
        {inlineOrigin && origin && kind.mod !== 'ai' && <span className="claim__origin-before">{origin}</span>}
        {omitText ? 'Источники факта' : claimText}
        {claim.source_ids.map((sid) => sourceIndex.has(sid) && (
          <button
            key={sid}
            type="button"
            className="claim__ref"
            title="Показать источник"
            aria-label={`Показать источник ${sourceIndex.get(sid)}`}
            onClick={() => onSource(sid)}
          >
            {sourceIndex.get(sid)}
          </button>
        ))}
        {inlineOrigin && origin && kind.mod === 'ai' && <>{' '}<span className="claim__origin-after">{origin}</span></>}
      </p>}
      {bankSources.length > 0 && (
        <details className="claim__bank-basis">
          <summary>{kind.mod === 'alfa' ? 'Основание в обзоре Альфа-Банка' : 'Основания вывода'}</summary>
          {bankSources.map((source) => (
            <BankDocumentDetails
              key={source.id}
              source={source}
              token={token}
              quote={claim.citations?.find(({ source_id }) => source_id === source.id)?.quote ?? source.excerpt}
            />
          ))}
          {otherSources.length > 0 && (
            <ul>
              {otherSources.map((source) => (
                <li key={source.id}>
                  <button type="button" className="claim__ref" title="Показать источник" onClick={() => onSource(source.id)}>
                    {sourceIndex.get(source.id)}
                  </button>
                  {' '}{sourceTitle(source)}
                  {citations.filter(({ source_id }) => source_id === source.id).map(({ quote }, index) => (
                    <blockquote className="source__excerpt" key={index}>{evidenceText(quote)}</blockquote>
                  ))}
                </li>
              ))}
            </ul>
          )}
        </details>
      )}
      {bankSources.length === 0 && citations.length > 0 && (
        <details>
          <summary>Цитаты источников</summary>
          {citations.map(({ source_id, quote }, index) => {
            const source = sourcesById?.get(source_id)
            const title = source && sourceTitle(source)
            const quoteText = evidenceText(quote)
            return (
              <blockquote className="source__excerpt" key={index}>
                {title && insightTextKey(title) !== insightTextKey(quoteText) && (
                  <p>{title}{source.bank_document && `, стр. ${source.bank_document.page}`}</p>
                )}
                {quoteText}{' '}
                {sourceIndex.has(source_id) && (
                  <button type="button" className="claim__ref" title="Показать источник" onClick={() => onSource(source_id)}>
                    {sourceIndex.get(source_id)}
                  </button>
                )}
              </blockquote>
            )
          })}
        </details>
      )}
      {children}
    </li>
  )
}
