// Тестовые учётки, которые создаёт `seed -demo-users` в go-api. Пароль у всех один — DEMO_AUTH_PASSWORD из .env.
export const demoAccounts = [
  { login: 'demo_cfo_1', companyId: 'U_9000001', role: 'cfo' },
  { login: 'demo_owner_1', companyId: 'U_9000001', role: 'owner' },
  { login: 'demo_treasurer_1', companyId: 'U_9000001', role: 'treasurer' },
  { login: 'demo_cfo_2', companyId: 'U_9000002', role: 'cfo' },
  { login: 'demo_cfo_3', companyId: 'U_9000003', role: 'cfo' },
  { login: 'demo_admin', companyId: null, role: null },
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
