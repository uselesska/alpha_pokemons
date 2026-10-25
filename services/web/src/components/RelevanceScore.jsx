export default function RelevanceScore({ relevance }) {
  const assessment = relevance?.assessment
  if (!assessment) return <span>Релевантность: оценка не рассчитана</span>
  return <details className="relevance-score">
    <summary>Релевантность: <strong>{Math.round(relevance.score * 100)}/100</strong> · {assessment.decision === 'direct' ? 'прямая связь' : 'условная связь'}</summary>
    <p>{assessment.limitation}</p>
    <ul>{assessment.factors.map((factor) => <li key={factor.code}>{factor.label}: <strong>{factor.points}/{factor.max_points}</strong></li>)}</ul>
    <small>Методика: {assessment.version}</small>
  </details>
}
