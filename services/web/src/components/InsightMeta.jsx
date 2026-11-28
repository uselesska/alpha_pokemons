import { dateFormat, impactTags, LEVEL } from '../shared/lib/insight.js'

export default function InsightMeta({ impact, publishedAt, bankView = false }) {
  const impactLevel = impact.level === 'unknown' ? null : LEVEL[impact.level]

  return (
    <span className="insight-meta">
      {impactTags(impact.direction).map(({ className, label }) => (
        <span key={className} className={`tag ${className}`}>{label}</span>
      ))}
      {bankView && <span className="tag tag--bank">Есть позиция банка</span>}
      {impactLevel && <span>Сила влияния: {impactLevel}</span>}
      <time className="insight-meta__date" dateTime={publishedAt}>{dateFormat.format(new Date(publishedAt))}</time>
    </span>
  )
}
