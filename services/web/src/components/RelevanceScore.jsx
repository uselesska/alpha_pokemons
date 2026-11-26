const DECISION_LABELS = {
  direct: 'Прямая связь',
  supported_conditional: 'Условная связь',
}

export default function RelevanceScore({ relevance, compact = false }) {
  const assessment = relevance?.assessment
  const decision = DECISION_LABELS[assessment?.decision]
  if (!decision || !Number.isFinite(relevance.score)) return null

  const label = <>Релевантность <strong>{Math.round(relevance.score * 100)}/100</strong> · {decision}</>
  if (compact) return <span className="relevance-score--compact">{label}</span>

  return (
    <details className="relevance-score">
      <summary>{label}</summary>
      <p>Индекс по правилам. Показывает, насколько вывод опирается на данные компании.</p>
      {assessment.limitation && <p>{assessment.limitation}</p>}
      <ul>
        {assessment.factors.map((factor) => (
          <li key={factor.code}>{factor.label}: <strong>{factor.points}/{factor.max_points}</strong></li>
        ))}
      </ul>
      <small>Методика: {assessment.version}</small>
    </details>
  )
}
