const TEXT = 'Инсайты сформированы ИИ и могут содержать ошибки. Они не являются официальной позицией или рекомендацией Альфа-Банка.'

export default function AiDisclaimer() {
  return <p className="ai-disclaimer" role="note">{TEXT}</p>
}
