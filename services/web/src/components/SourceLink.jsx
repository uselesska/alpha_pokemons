export default function SourceLink({ href, className, children }) {
  return (
    <a className={className ? `source-link ${className}` : 'source-link'} href={href} target="_blank" rel="noreferrer">
      <span className="source-link__label">{children}</span>
      <span className="source-link__arrow" aria-hidden="true">↗</span>
    </a>
  )
}
