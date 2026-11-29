import { dateFormat, impactLabel, impactTags } from '../shared/lib/insight.js'

export default function InsightMeta({ impact, publishedAt, bankView = false, showStrength = false }) {
  return (
    <span className="insight-meta">
      {impactTags(impact.direction).map(({ className, label }) => (
        <span key={className} className={`tag ${className}`}>{label}</span>
      ))}
      {bankView && <span className="tag tag--bank">Есть позиция банка</span>}
      {showStrength && impact.level !== 'unknown' && <span title={impact.basis}>{impactLabel(impact)}</span>}
      <time className="insight-meta__date" dateTime={publishedAt}>{dateFormat.format(new Date(publishedAt))}</time>
    </span>
  )
}
