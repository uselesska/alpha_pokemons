const TEXT = {
  full: 'Карточка сформирована ИИ на основе открытых источников и аналитики Альфа-Банка. Это не позиция, не рекомендация и не прогноз банка. Проверяйте выводы по указанным источникам.',
  compact: 'Инсайты сформированы ИИ и могут содержать ошибки. Не являются рекомендацией Альфа-Банка — проверяйте по источникам.',
  chat: 'Ответы генерирует ИИ, который может ошибаться. Это не позиция и не рекомендация банка — проверяйте по источникам.',
  inline: 'Ответ ИИ · проверяйте по источникам',
}

export default function AiDisclaimer({ variant = 'full', className = '' }) {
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
