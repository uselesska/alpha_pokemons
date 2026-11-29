export function plural(n, one, few, many) {
  const m10 = n % 10
  const m100 = n % 100
  if (m10 === 1 && m100 !== 11) return one
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few
  return many
}

export const dateFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' })

export function insightPath(id, groupCompany) {
  const path = `/cabinet/insights/${encodeURIComponent(id)}`
  return groupCompany ? `${path}?company=${encodeURIComponent(groupCompany)}` : path
}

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
  MAINOKVED_CODE: 'Основной код ОКВЭД',
  MAINOKVED_NAME: 'Основной вид деятельности',
  REGION: 'Регион регистрации',
  CITY: 'Город регистрации',
  AMOUNT_WORKERS_FNS_GRADATION: 'Численность сотрудников по ФНС',
  AMOUNT_WORKERS_SPARK_GRADATION: 'Численность сотрудников по СПАРК',
  REVENUE_COMPANY: 'Годовая выручка',
  FTS_COUNTRY_NAME: 'Страны внешней торговли',
  FTS_FLAG: 'Сведения ФТС',
  FACTORING_MARK: 'Признак факторинга',
}

function profileObservation(text, fallbackField) {
  try {
    const observation = JSON.parse(text)
    const path = observation?.path ?? fallbackField
    if (observation && typeof path === 'string' && Object.hasOwn(observation, 'value')) {
      return { path, value: observation.value }
    }
  } catch {
    // Older cards contain ordinary text.
  }
}

export function profileLabel(ref, label) {
  const fallbackField = (ref ?? '').replace(/^raw\./, '')
  const observation = profileObservation(label, Object.hasOwn(PROFILE_LABELS, fallbackField) ? fallbackField : undefined)
  const field = observation?.path.replace(/^raw\./, '') ?? fallbackField
  const name = Object.hasOwn(PROFILE_LABELS, field) ? PROFILE_LABELS[field] : 'Признак компании'
  if (!observation) return label || name

  const value = observation.value
  if (field.startsWith('CL_PRODUCT_') || field === 'FACTORING_MARK' || field === 'FTS_FLAG') {
    if ([0, '0', '0.0', false].includes(value)) return `${name}: ${field === 'FTS_FLAG' ? 'нет' : 'не отмечен'}`
    if ([1, '1', '1.0', true].includes(value)) return field === 'FTS_FLAG' ? `${name}: есть` : name
    return `${name}: значение не подтверждено`
  }
  if (typeof value === 'string' && value.trim()) return `${name}: ${value.trim()}`
  if (typeof value === 'number') return `${name}: ${value.toLocaleString('ru-RU')}`
  return name
}

export function evidenceText(text) {
  if (typeof text !== 'string' || !text.includes('{')) return text
  if (profileObservation(text)) return profileLabel(null, text)
  return text.replace(/\{(?:[^{}"]|"(?:[^"\\]|\\.)*")*\}/g, (part) =>
    profileObservation(part) ? profileLabel(null, part) : part,
  )
}

export function sourceTitle(source) {
  if (source.type === 'profile') {
    const observation = profileObservation(source.excerpt)
    const field = (observation?.path ?? source.title).replace(/^raw\./, '')
    if (Object.hasOwn(PROFILE_LABELS, field)) return PROFILE_LABELS[field]
    if (observation) return 'Признак компании'
  }
  const documents = {
    key_rate_0911: 'Обзор решения по ключевой ставке',
    macrostat_7m26: 'Макроэкономика: итоги семи месяцев',
  }
  return source.type === 'alfa' ? documents[source.title] ?? source.title : source.title
}

export function insightTextKey(value) {
  return value?.trim().replace(/\s+/g, ' ').replace(/[.;]+$/, '').toLowerCase() ?? ''
}

export function distinctGaps(items) {
  const seen = new Set()
  return (Array.isArray(items) ? items : []).filter((item) => typeof item === 'string').map(evidenceText).filter((item) => {
    const key = insightTextKey(item)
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
  return evidenceText(relevance?.explanation?.trim() || companyClaims.find((claim) => claim.text?.trim())?.text.trim())
}
