// Учётки mvp_<id>_<роль> и mvp_admin создаёт ml-seed (ml/mvp_integration/seed.py); список — его же --web-list.
import companyData from './demo-companies.json'

export const demoCompanies = companyData

export const demoAccounts = [
  ...demoCompanies.flatMap((company) => company.roles.map(({ role, login }) => ({
    login, companyId: company.id, role,
  }))),
  { login: 'mvp_admin', companyId: null, role: null },
].filter((account, index, accounts) => accounts.findIndex((item) => item.login === account.login) === index)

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
