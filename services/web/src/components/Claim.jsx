import BankDocumentDetails from './BankDocumentDetails.jsx'
import { evidenceText, sourceTitle } from '../shared/lib/insight.js'

// Утверждение карточки или ответа чата. Стили — в pages/InsightPage.css.
// Метка происхождения — критерий 3 кейса: факт, позиция банка и вывод модели видны раздельно.
const KIND = {
  fact: { label: 'Факт', mod: 'fact' },
  alfa_view: { label: 'Позиция Альфа-Банка', mod: 'alfa' },
  ai_inference: { label: 'Вывод ИИ', mod: 'ai' },
}

export default function Claim({ claim, sourceIndex, onSource, sourcesById, token, position, children }) {
  const bankSources = claim.source_ids
    .map((id) => sourcesById?.get(id))
    .filter((source) => source?.type === 'alfa' && source.bank_document)
  const bankIds = new Set(bankSources.map((source) => source.id))
  const citations = claim.citations?.filter(({ source_id }) => !bankIds.has(source_id)) ?? []
  const otherSources = claim.source_ids
    .map((id) => sourcesById?.get(id))
    .filter((source) => source && !bankIds.has(source.id))
  const kind = KIND[claim.kind] ?? KIND.ai_inference
  return (
    <li className={`claim claim--${kind.mod}`}>
      <div className="claim__origin">
        <span className={`claim-kind claim-kind--${kind.mod}`}>{position && `${position}. `}{kind.label}</span>
        {kind.mod === 'ai' && <span className="claim__notice">Не является позицией Альфа-Банка</span>}
      </div>
      <p className="claim__text">
        {evidenceText(claim.text)}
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
      </p>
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
            return (
              <blockquote className="source__excerpt" key={index}>
                {source && <p>{sourceTitle(source)}{source.bank_document && `, стр. ${source.bank_document.page}`}</p>}
                {evidenceText(quote)}{' '}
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
