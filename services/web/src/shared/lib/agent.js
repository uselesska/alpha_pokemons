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
  draft_insight: 'Пишет черновик карточки',
  critic: 'Критик проверяет вывод',
  revise: 'Исправляет замечания критика',
  final: 'Итоговый вывод',
}

export const STAGE_NAMES = {
  plan: 'План', tool: 'Инструмент', llm: 'Модель', draft: 'Черновик', critic: 'Критик', revise: 'Исправление', final: 'Итог',
}

// Незнакомое имя (новый инструмент агента) — подпись по стадии и само имя.
export function stepName(step) {
  return STEP_NAMES[step.name] ?? `${STAGE_NAMES[step.stage] ?? step.stage}: ${step.name}`
}
