export const numberFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 })

// Порог крупного бизнеса по кейсу — выручка больше 15 млрд ₽.
export const LARGE_BUSINESS_RUB = 15e9

// Суммы приходят строкой (MoneyRUB) ради точности; для подписи float достаточно. null — суммы нет.
export function formatRub(value) {
  if (value == null) return null
  const n = Number(value)
  if (n >= 1e9) return `${numberFormat.format(n / 1e9)} млрд ₽`
  if (n >= 1e6) return `${numberFormat.format(n / 1e6)} млн ₽`
  return `${numberFormat.format(n)} ₽`
}
