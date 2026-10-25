// Локальные учётки интеграционного демо создаёт ml.mvp_integration.bootstrap_demo.
export const demoAccounts = [
  { login: 'mvp_cfo', companyId: 'U_19717', role: 'cfo' },
  { login: 'mvp_retail_ceo', companyId: 'U_19717', role: 'ceo' },
  { login: 'mvp_industry_ceo', companyId: 'U_107248', role: 'ceo' },
  { login: 'mvp_other_treasurer', companyId: 'U_102920', role: 'treasurer' },
  { login: 'mvp_reviewer', companyId: null, role: null },
]

export const ROLE_LABELS = {
  owner: 'Собственник',
  ceo: 'Генеральный директор',
  cfo: 'Финансовый директор',
  chief_accountant: 'Главный бухгалтер',
  treasurer: 'Казначей',
}

// У администратора бизнес-роли нет.
export function roleLabel(role) {
  return role ? ROLE_LABELS[role] ?? role : 'Администратор'
}

// Счетов в API нет — остаются макетом.
export const accounts = [
  { id: 'rub', title: 'Расчетный счет', number: '40702 810 **** 4417', balance: '1 284 530 118,40 ₽' },
  { id: 'usd', title: 'Валютный счет USD', number: '40702 810 **** 4417', balance: '389 120 550,00 ₽' },
]
