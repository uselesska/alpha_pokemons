export default function RelevanceScore({ relevance, compact = false }) {
  const assessment = relevance?.assessment
  const decision = assessment?.decision
  if (!['direct', 'supported_conditional'].includes(decision) || !Number.isFinite(relevance.score)) return null

  const label = (
    <>
      Релевантность <strong>{Math.round(relevance.score * 100)}/100</strong>
      {decision === 'direct' && ' · Прямая связь'}
    </>
  )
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
    </details>
  )
}
