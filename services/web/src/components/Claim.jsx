// Утверждение карточки или ответа чата. Стили — в pages/InsightPage.css.
// Метка происхождения — критерий 3 кейса: факт, позиция банка и вывод модели видны раздельно.
const KIND = {
  fact: { label: 'Факт', mod: 'fact' },
  alfa_view: { label: 'Позиция Альфа-Банка', mod: 'alfa' },
  ai_inference: { label: 'Вывод AI', mod: 'ai' },
}

export default function Claim({ claim, sourceIndex, onSource, children }) {
  const kind = KIND[claim.kind] ?? KIND.ai_inference
  return (
    <li className={`claim claim--${kind.mod}`}>
      <span className={`claim-kind claim-kind--${kind.mod}`}>{kind.label}</span>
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
