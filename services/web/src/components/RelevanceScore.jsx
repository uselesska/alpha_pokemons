import { useEffect, useId, useState } from 'react'

export default function RelevanceScore({ relevance, compact = false }) {
  const tooltipId = useId()
  const [mode, setMode] = useState(null)
  useEffect(() => {
    if (!mode) return
    const dismiss = (event) => {
      if (event.key === 'Escape') setMode(null)
    }
    document.addEventListener('keydown', dismiss)
    return () => document.removeEventListener('keydown', dismiss)
  }, [mode])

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
    <div
      className="relevance-score"
      onPointerEnter={(event) => {
        if (event.pointerType === 'mouse') setMode((current) => current ?? 'hover')
      }}
      onPointerLeave={() => setMode((current) => current === 'hover' ? null : current)}
    >
      <button
        type="button"
        className="relevance-score__trigger"
        aria-expanded={Boolean(mode)}
        aria-controls={tooltipId}
        onFocus={(event) => {
          if (event.currentTarget.matches(':focus-visible')) setMode((current) => current ?? 'focus')
        }}
        onBlur={() => setMode((current) => current === 'hover' ? current : null)}
        onClick={() => setMode((current) => current === 'pinned' ? null : 'pinned')}
      >
        Релевантность <strong>{Math.round(relevance.score * 100)} из 100</strong>
      </button>
      <div className="relevance-score__details" id={tooltipId} hidden={!mode}>
        <p>Индекс по правилам. Показывает, насколько вывод опирается на данные компании.</p>
        {assessment.limitation && <p>{assessment.limitation}</p>}
        <ul>
          {assessment.factors.map((factor) => (
            <li key={factor.code}>{factor.label}: <strong>{factor.points}/{factor.max_points}</strong></li>
          ))}
        </ul>
      </div>
    </div>
  )
}
