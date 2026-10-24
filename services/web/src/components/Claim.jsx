// Утверждение карточки или ответа чата. Стили — в pages/InsightPage.css.
// Метка происхождения — критерий 3 кейса: факт, позиция банка и вывод модели видны раздельно.
const KIND = {
  fact: { label: 'Факт', className: 'claim-kind--fact' },
  alfa_view: { label: 'Позиция Альфа-Банка', className: 'claim-kind--alfa' },
  ai_inference: { label: 'Вывод AI', className: 'claim-kind--ai' },
}

export default function Claim({ claim, sourceIndex, onSource, children }) {
  const kind = KIND[claim.kind] ?? KIND.ai_inference
  return (
    <li className="claim">
      <span className={`claim-kind ${kind.className}`}>{kind.label}</span>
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
      {children}
    </li>
  )
}
