export function plural(n, one, few, many) {
  const m10 = n % 10
  const m100 = n % 100
  if (m10 === 1 && m100 !== 11) return one
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few
  return many
}

export const dateFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' })

// Трёхступенчатая шкала карточки: сила влияния, значимость риска, уверенность в выводе.
export const LEVEL = { low: 'низкая', medium: 'средняя', high: 'высокая', unknown: 'не рассчитана' }

export function impactLabel(impact) {
  if (impact.level === 'unknown') return 'Недостаточно данных для оценки влияния'
  const label = impact.basis ? 'Сила потенциального влияния' : 'Сила влияния'
  return `${label} — ${LEVEL[impact.level]}`
}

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

const PROFILE_LABELS = {
  CL_PRODUCT_DEP_MARK: 'Признак депозитного продукта',
  CL_PRODUCT_LEA_MARK: 'Признак лизингового продукта',
  CL_PRODUCT_LOA_MARK: 'Признак кредитного продукта',
  CL_PRODUCT_RKO_MARK: 'Расчётно-кассовое обслуживание',
  CL_PRODUCT_GAR_MARK: 'Признак банковской гарантии',
  CL_PRODUCT_ZPP_MARK: 'Признак зарплатного проекта',
  MAINOKVED_NAME: 'Основной вид деятельности',
}

// Presentation only: the reviewed card and source values stay unchanged.
export function profileLabel(ref, label) {
  const name = PROFILE_LABELS[ref]
  if (!name) return label
  try {
    const observed = JSON.parse(label)
    if (ref === 'MAINOKVED_NAME') return `${name}: ${observed.value}`
    if (observed.value === '0' || observed.value === '0.0') return `${name}: не отмечен`
    if (observed.value === '1' || observed.value === '1.0') return name
    return `${name}: значение не подтверждено`
  } catch {
    return label
  }
}

export function sourceTitle(source) {
  if (source.type === 'profile') return PROFILE_LABELS[source.title] ?? source.title
  const documents = {
    key_rate_0911: 'Обзор решения по ключевой ставке',
    macrostat_7m26: 'Макроэкономика: итоги семи месяцев',
  }
  return source.type === 'alfa' ? documents[source.title] ?? source.title : source.title
}

export function distinctGaps(items) {
  const seen = new Set()
  return (Array.isArray(items) ? items : []).filter((item) => {
    if (typeof item !== 'string') return false
    const key = item.trim().replace(/\s+/g, ' ').replace(/[.;]+$/, '').toLowerCase()
    if (!key || seen.has(key)) return false
    seen.add(key)
    return true
  })
}

export function sourceUrl(source) {
  if (!URL.canParse(source.url)) return null
  const url = new URL(source.url)
  if (!['https:', 'http:'].includes(url.protocol) || url.hostname.endsWith('.invalid')) return null
  const page = source.bank_document?.page
  if (/\.pdf$/i.test(url.pathname) && Number.isInteger(page) && page > 0) {
    const fragment = new URLSearchParams(url.hash.slice(1))
    fragment.set('page', String(page))
    url.hash = fragment.toString()
  }
  return url.href
}


export function relevanceExplanation(relevance, companyClaims = []) {
  return relevance?.explanation?.trim() || companyClaims.find((claim) => claim.text?.trim())?.text.trim()
}
