import { evidenceText } from './insight.js'

// Подписи шагов агента — общие для чата (живые шаги по SSE) и панели трассы.
const STEP_NAMES = {
  plan: 'Составляет план',
  get_event_facts: 'Смотрит факты события',
  get_company_profile: 'Смотрит профиль компании',
  get_counterparty_exposure: 'Смотрит граф платежей',
  search_alfa_research: 'Ищет в аналитике Альфа-Банка',
  retrieve_verified_card_claims: 'Выбирает утверждения карточки',
  verify_additional_evidence: 'Сверяет новые источники с выводом',
  search_news: 'Ищет в новостях',
  draft_answer: 'Пишет черновик ответа',
  draft_answer_fallback: 'Готовит черновик на резервной модели',
  draft_insight: 'Пишет черновик карточки',
  critic: 'Критик проверяет вывод',
  revise: 'Исправляет замечания критика',
  final: 'Итоговый вывод',
}

export const STAGE_NAMES = {
  plan: 'План', tool: 'Инструмент', llm: 'Модель', draft: 'Черновик', critic: 'Критик', revise: 'Исправление', final: 'Итог',
}

export function stepName(step) {
  return STEP_NAMES[step.name] ?? STAGE_NAMES[step.stage] ?? 'Шаг агента'
}

export function stepSummary(step) {
  const summary = evidenceText(step.summary)
  if (step.stage === 'critic' && /\b(?:source_ids?|feature_refs|matched_features)\b/.test(summary ?? '')) {
    return 'Критик попросил уточнить, на каких данных основан вывод.'
  }
  if (step.name === 'get_company_profile') {
    return summary?.replace(/[;\s]*\{\s*"path"\s*:[\s\S]*$/, '…')
  }
  if (step.stage === 'plan') {
    return summary?.replace(/Инструменты: ([a-z_]+(?:, [a-z_]+)*)\.?$/, (_, tools) =>
      `Инструменты: ${tools.split(', ').map((name) => stepName({ name, stage: 'tool' })).join(', ')}.`,
    )
  }
  return summary
}
