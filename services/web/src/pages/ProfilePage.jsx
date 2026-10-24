import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import { okvedClassName } from '../shared/lib/okved.js'
import './ProfilePage.css'

// Порог крупного бизнеса по кейсу — выручка больше 15 млрд ₽.
const LARGE_BUSINESS_RUB = 15e9

const PRODUCTS = [
  { id: 'rko', label: 'Расчётно-кассовое обслуживание' },
  { id: 'loans', label: 'Кредиты' },
  { id: 'guarantees', label: 'Банковские гарантии' },
  { id: 'leasing', label: 'Лизинг' },
  { id: 'factoring', label: 'Факторинг' },
  { id: 'deposits', label: 'Депозиты' },
  { id: 'payroll', label: 'Зарплатный проект' },
]

// Пути из data_gaps (см. CompanyProfile.data_gaps в OpenAPI) → человеческие подписи.
const GAP_LABELS = {
  'industry.okved_code': 'Код ОКВЭД',
  'industry.okved_name': 'Основной вид деятельности',
  'scale.annual_revenue_rub': 'Годовая выручка',
  'scale.employees': 'Численность сотрудников',
  'location.region': 'Регион регистрации',
  'foreign_trade.has_customs_data': 'Сведения ФТС',
  'foreign_trade.countries': 'Страны ВЭД',
  'counterparties.outgoing.industries': 'Отрасли части поставщиков',
  'counterparties.incoming.industries': 'Отрасли части покупателей',
  ...Object.fromEntries(PRODUCTS.map((p) => [`bank_products.${p.id}`, `Продукт «${p.label}»`])),
}

const NO_DATA = 'Нет данных'

const updatedFormat = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' })
const numberFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 })
const percentFormat = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 0 })

// Суммы приходят строкой ради точности; для подписи float достаточно.
function formatRub(value) {
  if (value == null) return NO_DATA
  const n = Number(value)
  if (n >= 1e9) return `${numberFormat.format(n / 1e9)} млрд ₽`
  if (n >= 1e6) return `${numberFormat.format(n / 1e6)} млн ₽`
  return `${numberFormat.format(n)} ₽`
}

// ФТС отдаёт страны капсом: «ЮЖНАЯ КОРЕЯ» → «Южная Корея».
function titleCase(s) {
  return s.toLowerCase().replace(/(^|[\s-])(\S)/g, (_, sep, ch) => sep + ch.toUpperCase())
}

// Профиль уже загружен при входе (App.loadUser); запрашиваем снова, только если тогда он не загрузился.
function useProfile(user, onSessionExpired) {
  const needFetch = user.accessRole === 'company_user' && !user.profile
  const [state, setState] = useState({ token: null })
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    if (!needFetch) return
    const ctrl = new AbortController()
    api.companyProfile(user.token, { signal: ctrl.signal })
      .then((profile) => setState({ token: user.token, status: 'ready', profile }))
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 401) {
          expire()
          return
        }
        setState({ token: user.token, status: 'error' })
      })
    return () => ctrl.abort()
  }, [user.token, needFetch])

  if (user.accessRole !== 'company_user') return { status: 'unavailable' }
  if (user.profile) return { status: 'ready', profile: user.profile }
  if (state.token !== user.token) return { status: 'loading' }
  return state
}

function Field({ label, value, hint }) {
  return (
    <div className="profile-field">
      <dt className="profile-field__label">{label}</dt>
      <dd className={`profile-field__value${value == null ? ' profile-field__value--empty' : ''}`}>
        {value ?? NO_DATA}
      </dd>
      {hint && <dd className="profile-field__hint">{hint}</dd>}
    </div>
  )
}

function Section({ title, why, children, wide }) {
  return (
    <section className={`profile-section${wide ? ' profile-section--wide' : ''}`}>
      <h2 className="profile-section__title">{title}</h2>
      {why && <p className="profile-section__why">{why}</p>}
      {children}
    </section>
  )
}

function Exposure({ title, subtitle, data }) {
  return (
    <div className="exposure">
      <h3 className="exposure__title">{title}</h3>
      <p className="exposure__subtitle">{subtitle}</p>
      {data.counterparties_count === 0 ? (
        <p className="exposure__empty">Платежей в этом направлении в данных нет.</p>
      ) : (
        <>
          <dl className="profile-fields">
            <Field label="Контрагентов" value={numberFormat.format(data.counterparties_count)} />
            <Field label="Сумма платежей" value={formatRub(data.total_amount_rub)} />
            <Field
              label="Отрасль известна"
              value={data.known_industry_payment_share == null ? null : percentFormat.format(data.known_industry_payment_share)}
              hint={`у ${data.known_industry_count} из ${data.counterparties_count} контрагентов, доля от суммы`}
            />
          </dl>
          {data.top_industries.length > 0 && (
            <ul className="exposure__bars">
              {data.top_industries.map((ind) => (
                <li key={ind.okved_class} className="exposure__bar">
                  <span className="exposure__bar-label">
                    {okvedClassName(ind.okved_class) ?? 'Отрасль без названия'}
                    <span className="exposure__bar-code">ОКВЭД {ind.okved_class}</span>
                  </span>
                  <span className="exposure__bar-track">
                    <span className="exposure__bar-fill" style={{ width: `${ind.payment_share * 100}%` }} />
                  </span>
                  <span className="exposure__bar-value">
                    <b>{percentFormat.format(ind.payment_share)}</b> {formatRub(ind.amount_rub)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}

function ProfileBody({ profile }) {
  const { industry, scale, location, bank_products: products, foreign_trade: ved, group, counterparties } = profile
  const revenue = scale.annual_revenue_rub == null ? null : Number(scale.annual_revenue_rub)

  return (
    <div className="profile__grid">
      <Section title="Отрасль" why="Отраслевые новости, цены на сырьё и регулирование отбираем по основному ОКВЭД.">
        <dl className="profile-fields">
          <Field label="Основной вид деятельности" value={industry.okved_name} />
          <Field label="Код ОКВЭД" value={industry.okved_code} />
        </dl>
      </Section>

      <Section title="Масштаб" why="От масштаба зависит, насколько событие ощутимо для бизнеса в деньгах.">
        <dl className="profile-fields">
          <Field
            label="Годовая выручка"
            value={revenue == null ? null : formatRub(scale.annual_revenue_rub)}
            hint={revenue != null && revenue > LARGE_BUSINESS_RUB ? 'Крупный бизнес: выручка больше 15 млрд ₽' : undefined}
          />
          <Field label="Сотрудников по ФНС" value={scale.employees_fns} />
          <Field label="Сотрудников по СПАРК" value={scale.employees_spark} />
        </dl>
      </Section>

      <Section title="География" why="Региональные меры поддержки, налоги и события на рынке труда.">
        <dl className="profile-fields">
          <Field label="Регион регистрации" value={location.region} />
          <Field label="Город" value={location.city} />
        </dl>
      </Section>

      <Section title="Группа компаний" why="События у компаний группы могут затрагивать и вас.">
        <dl className="profile-fields">
          <Field label="Группа" value={group.id} />
          <Field
            label="Компаний в группе"
            value={group.known_companies_count == null ? null : numberFormat.format(group.known_companies_count)}
            hint={group.known_companies_count != null ? 'включая вашу, по данным банка' : undefined}
          />
        </dl>
      </Section>

      <Section title="Продукты Альфа-Банка" why="Ставка ЦБ, курсы и регулирование по-разному влияют на кредиты, депозиты и лизинг.">
        <ul className="products">
          {PRODUCTS.map((p) => {
            const v = products[p.id]
            const mod = v == null ? 'unknown' : v ? 'yes' : 'no'
            return (
              <li key={p.id} className="product">
                <span>{p.label}</span>
                <span className={`product__status product__status--${mod}`}>
                  {v == null ? NO_DATA : v ? 'Подключён' : 'Нет'}
                </span>
              </li>
            )
          })}
        </ul>
      </Section>

      <Section title="Внешнеэкономическая деятельность" why="Санкции, пошлины, курсы валют и логистика по странам-партнёрам.">
        <dl className="profile-fields">
          <Field
            label="Сведения ФТС"
            value={ved.has_customs_data == null ? null : ved.has_customs_data ? 'Есть' : 'Нет'}
          />
        </dl>
        {ved.countries.length > 0 && (
          <div className="profile-chips">
            {ved.countries.map((c) => <span key={c} className="profile-chip">{titleCase(c)}</span>)}
          </div>
        )}
      </Section>

      <Section
        wide
        title="Контрагенты"
        why="По платежам видно, от каких отраслей зависят выручка и закупки: события у них отражаются на вас."
      >
        <div className="exposures">
          <Exposure title="Покупатели" subtitle="Кто платит вам" data={counterparties.incoming} />
          <Exposure title="Поставщики" subtitle="Кому платите вы" data={counterparties.outgoing} />
        </div>
      </Section>
    </div>
  )
}

// Компания одной фразой: отрасль крупно, ниже регион и масштаб.
function portrait(profile) {
  const { industry, location, scale } = profile
  const revenue = scale.annual_revenue_rub == null ? null : Number(scale.annual_revenue_rub)
  const details = [
    location.region,
    revenue != null && `выручка ${formatRub(scale.annual_revenue_rub)}`,
    revenue != null && revenue > LARGE_BUSINESS_RUB && 'крупный бизнес',
  ].filter(Boolean).join(', ')
  return (
    <>
      <span className="profile-hero__industry">{industry.okved_name ?? 'Отрасль не указана'}</span>
      {details && <span className="profile-hero__details">{details}</span>}
    </>
  )
}

function sourceLine(profile) {
  if (profile.data_source === 'demo_fixture') return `Демо-данные компании ${profile.company_id}`
  const updated = profile.data_updated_at && `, обновлены ${updatedFormat.format(new Date(profile.data_updated_at))}`
  return `Данные банка по компании ${profile.company_id}${updated || ''}`
}

const STATUS_TEXT = {
  loading: 'Загружаем профиль…',
  error: 'Не удалось загрузить профиль. Попробуйте обновить страницу.',
  unavailable: 'У администратора нет собственной компании, поэтому профиля нет.',
}

export default function ProfilePage({ user, onBack, onSessionExpired }) {
  const { status, profile } = useProfile(user, onSessionExpired)

  return (
    <main className="content profile">
      <button type="button" className="page-back" onClick={onBack}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M15 5l-7 7 7 7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        К ленте
      </button>

      {/* Продолжение промо «Узнай признаки» из ленты: тот же цвет и то же здание. */}
      <section className="profile-hero">
        <img className="profile-hero__art" src="/assets/insights/building.png" alt="" />
        <h1 className="page-title">Как мы видим ваш бизнес</h1>
        {status === 'ready' && <p className="profile-hero__portrait">{portrait(profile)}</p>}
        <p className="profile-hero__lead">
          По этим признакам мы отбираем события в ленту и объясняем, как они влияют на компанию.
        </p>
        {status === 'ready' && <p className="profile-hero__source">{sourceLine(profile)}</p>}
      </section>

      {status !== 'ready' ? (
        <p className="insights__empty">{STATUS_TEXT[status]}</p>
      ) : (
        <>
          {profile.data_gaps.length > 0 && (
            <section className="profile-gaps">
              <h2 className="profile-gaps__title">Чего мы пока не знаем</h2>
              <p className="profile-gaps__text">
                Эти признаки не учитываются при отборе, поэтому часть событий может пройти мимо ленты.
              </p>
              <div className="profile-chips">
                {profile.data_gaps.map((g) => <span key={g} className="profile-chip profile-chip--gap">{GAP_LABELS[g] ?? g}</span>)}
              </div>
            </section>
          )}

          <ProfileBody profile={profile} />
        </>
      )}
    </main>
  )
}
