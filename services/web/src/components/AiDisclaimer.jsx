const TEXT = {
  compact: 'Инсайты сформированы ИИ и могут содержать ошибки. Они не являются официальной позицией или рекомендацией Альфа-Банка.',
  chat: 'Ответы генерирует ИИ, который может ошибаться. Это не позиция и не рекомендация банка — проверяйте по источникам.',
}

export default function AiDisclaimer({ variant = 'compact', className = '' }) {
  return (
    <p
      className={`ai-disclaimer ai-disclaimer--${variant} ${className}`.trim()}
      role="note"
      aria-label="Предупреждение: контент сформирован ИИ"
    >
      <span className="ai-disclaimer__badge claim-kind claim-kind--ai" aria-hidden="true">ИИ</span>
      <span className="ai-disclaimer__text">{TEXT[variant]}</span>
    </p>
  )
}
