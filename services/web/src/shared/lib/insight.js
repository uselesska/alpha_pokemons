export function plural(n, one, few, many) {
  const m10 = n % 10
  const m100 = n % 100
  if (m10 === 1 && m100 !== 11) return one
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few
  return many
}

export const dateFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' })

// Трёхступенчатая шкала карточки: сила влияния, значимость риска, уверенность в выводе.
export const LEVEL = { low: 'низкая', medium: 'средняя', high: 'высокая' }

export const TAG = {
  risk: { label: 'Риск', className: 'tag--risk' },
  opportunity: { label: 'Возможность', className: 'tag--opportunity' },
  neutral: { label: 'Нейтрально', className: 'tag--neutral' },
}

// Смешанное влияние показываем двумя бейджами: «Возможность» и «Риск».
export function impactTags(direction) {
  if (direction === 'mixed') return [TAG.opportunity, TAG.risk]
  return [TAG[direction] ?? TAG.neutral]
}

// В highlights карточки ленты попадает первое утверждение позиции банка, если она есть.
export function hasBankView(item) {
  return item.highlights.some((c) => c.kind === 'alfa_view')
}
