// Утверждение карточки или ответа чата. Стили — в pages/InsightPage.css.
// Метка происхождения — критерий 3 кейса: факт, позиция банка и вывод модели видны раздельно.
const KIND = {
  fact: { label: 'Факт', mod: 'fact' },
  alfa_view: { label: 'Позиция Альфа-Банка', mod: 'alfa' },
  ai_inference: { label: 'Вывод AI', mod: 'ai' },
}

export default function Claim({ claim, sourceIndex, onSource, sourceById, position, children }) {
  const kind = KIND[claim.kind] ?? KIND.ai_inference
  return (
    <li className={`claim claim--${kind.mod}`}>
      <span className={`claim-kind claim-kind--${kind.mod}`}>{position && `${position}. `}{kind.label}</span>
      <p className="claim__text">
        {claim.text}
        {claim.source_ids.map((sid) => sourceIndex.has(sid) && (
          <button
            key={sid}
            type="button"
            className="claim__ref"
            title="Показать источник"
            onClick={() => onSource(sid)}
          >
            {sourceIndex.get(sid)}
          </button>
        ))}
      </p>
      {claim.citations?.length > 0 && (
        <details>
          <summary>Цитаты источников</summary>
          {claim.citations.map(({ source_id, quote }, index) => (
            <blockquote className="source__excerpt" key={index}>
              {sourceById?.has(source_id) && (
                <p>{sourceById.get(source_id).title}
                  {sourceById.get(source_id).bank_document && `, стр. ${sourceById.get(source_id).bank_document.page}`}
                </p>
              )}
              {quote}{' '}
              {sourceIndex.has(source_id) && (
                <button type="button" className="claim__ref" title="Показать источник" onClick={() => onSource(source_id)}>
                  {sourceIndex.get(source_id)}
                </button>
              )}
            </blockquote>
          ))}
        </details>
      )}
      {children}
    </li>
  )
}
