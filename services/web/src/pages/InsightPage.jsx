import { useCallback, useEffect, useEffectEvent, useState } from 'react'
import { api } from '../shared/api/client.js'
import { dateFormat, impactTags, profileLabel } from '../shared/lib/insight.js'
import RelevanceScore from '../components/RelevanceScore.jsx'
import Claim from '../components/Claim.jsx'
import InsightChat from '../components/InsightChat.jsx'
import useAsk from '../shared/lib/useAsk.js'
import SourceItem from '../components/SourceItem.jsx'
import TracePanel from '../components/TracePanel.jsx'
import './InsightPage.css'

const LEVEL = { low: 'низкая', medium: 'средняя', high: 'высокая', unknown: 'не рассчитана' }
const HORIZON = { short: 'до 3 месяцев', medium: '3–12 месяцев', long: 'больше года' }
const ACTION_TYPE = { step: 'Шаг', question: 'Вопрос для анализа', scenario: 'Сценарий' }

// Код продукта приходит от агента; незнакомый показываем как есть.
const BANK_PRODUCTS = {
  credit_refinancing: 'Рефинансирование кредитов',
  interest_rate_hedge: 'Хеджирование процентного риска',
  factoring: 'Факторинг',
  leasing: 'Лизинг',
  deposit: 'Депозиты',
  payroll_benefits: 'Зарплатный проект',
  ved_support: 'Сопровождение ВЭД',
}

const SOURCE_GROUPS = [
  { type: 'news', title: 'Новости' },
  { type: 'alfa', title: 'Аналитика Альфа-Банка' },
  { type: 'profile', title: 'Признаки компании' },
  { type: 'graph', title: 'Связи с контрагентами' },
]

function useInsight(user, id, onSessionExpired) {
  const key = `${user.token}:${id}`
  const [state, setState] = useState({ key: null })
  const expire = useEffectEvent(onSessionExpired)

  useEffect(() => {
    const ctrl = new AbortController()
    api.insight(user.token, id, { signal: ctrl.signal })
      .then((insight) => setState({ key, status: 'ready', insight }))
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 401) {
          expire()
          return
        }
        setState({ key, status: err.status === 404 ? 'missing' : 'error' })
      })
    return () => ctrl.abort()
  }, [key, user.token, id])

  if (state.key !== key) return { status: 'loading' }
  return state
}

function Block({ n, title, children }) {
  return (
    <section className="insight-block">
      <h2 className="insight-block__title">
        <span className="insight-block__n">{n}</span>
        {title}
      </h2>
      {children}
    </section>
  )
}

function Consequences({ title, items, mod, ...claimProps }) {
  return (
    <div className={`consequences consequences--${mod}`}>
      <h3 className="consequences__title">{title}</h3>
      {items.length > 0 ? (
        <ul className="claims">
          {items.map((c, i) => (
            <Claim key={i} claim={c} {...claimProps}>
              <p className="claim__meta">
                Значимость: {LEVEL[c.level]}
                {c.horizon && ` · горизонт: ${HORIZON[c.horizon]}`}
              </p>
            </Claim>
          ))}
        </ul>
      ) : (
        <p className="insight-block__empty">Не выявлено.</p>
      )}
    </div>
  )
}

// Чат на телефоне закрывает всю страницу: чтобы показать источник, его приходится свернуть.
const fullScreenChat = () => window.matchMedia('(max-width: 640px)').matches

function InsightBody({ user, insight, onSessionExpired }) {
  const [activeSource, setActiveSource] = useState(null)
  const [chatOpen, setChatOpen] = useState(false)
  const chat = useAsk(user, insight.id, onSessionExpired)
  const openChat = () => setChatOpen(true)
  const closeChat = useCallback(() => setChatOpen(false), [])
  const askAbout = (question) => {
    chat.send(question)
    setChatOpen(true)
  }
  // Номера источников — по порядку в карточке, как сноски.
  const sourceIndex = new Map(insight.sources.map((s, i) => [s.id, i + 1]))
  const showSource = (sid) => {
    setActiveSource(sid)
    if (fullScreenChat()) setChatOpen(false)
    document.getElementById(`src-${sid}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  const claimProps = { sourceIndex, onSource: showSource }
  const { relevance } = insight

  return (
    <>
      <header className="insight-head">
        <div className="insight-head__meta">
          {impactTags(insight.impact.direction).map((tag) => (
            <span key={tag.className} className={`tag ${tag.className}`}>{tag.label}</span>
          ))}
          <span className="insight-head__level">Сила влияния: {LEVEL[insight.impact.level]}</span>
          <span className="insight-head__date">{dateFormat.format(new Date(insight.event.published_at))}</span>
          <button type="button" className="insight-head__ask" onClick={openChat}>Спросить по карточке</button>
        </div>
        <h1 className="insight-head__title">{insight.headline}</h1>
        <RelevanceScore relevance={relevance} />

        <div className="insight-why">
          <p className="insight-why__label">Почему вы это видите</p>
          {relevance.explanation && <p className="insight-why__text">{relevance.explanation}</p>}
          {relevance.matched_features.length > 0 && (
            <div className="insight-why__chips">
              {relevance.matched_features.map((f) => <span key={f.ref} className="feed-chip">{profileLabel(f.ref, f.label)}</span>)}
            </div>
          )}
        </div>
      </header>

      <Block n={1} title="Что произошло">
        <p className="insight-block__lead">{insight.event.title}</p>
        <ul className="claims">
          {insight.event.facts.map((c, i) => <Claim key={i} claim={c} {...claimProps} />)}
        </ul>
      </Block>

      <Block n={2} title="Почему это важно вам">
        <ul className="claims">
          {insight.why_it_matters.map((c, i) => <Claim key={i} claim={c} {...claimProps} />)}
        </ul>
      </Block>

      <Block n={3} title="Последствия">
        <div className="consequences-grid">
          <Consequences title="Риски" mod="risk" items={insight.risks} {...claimProps} />
          <Consequences title="Возможности" mod="opportunity" items={insight.opportunities} {...claimProps} />
        </div>
      </Block>

      <Block n={4} title="Что можно сделать">
        <ul className="claims">
          {insight.actions.map((c, i) => (
            <Claim key={i} claim={c} {...claimProps}>
              <p className="claim__meta">
                {ACTION_TYPE[c.action_type]}
                {c.bank_product && (
                  <span className="claim__product">{BANK_PRODUCTS[c.bank_product] ?? c.bank_product}</span>
                )}
                {c.action_type === 'question' && (
                  <button type="button" className="claim__ask" disabled={chat.running} onClick={() => askAbout(c.text)}>
                    Спросить агента
                  </button>
                )}
              </p>
            </Claim>
          ))}
        </ul>
      </Block>

      <Block n={5} title="Как это оценивает Альфа-Банк">
        {insight.bank_view.length > 0 ? (
          <ul className="claims">
            {insight.bank_view.map((c, i) => <Claim key={i} claim={c} {...claimProps} />)}
          </ul>
        ) : (
          <p className="insight-block__empty">По этому событию у аналитиков банка пока нет позиции.</p>
        )}
      </Block>

      <Block n={6} title="На чём основан вывод">
        <p className="insight-block__lead">
          Уверенность в выводе: {LEVEL[insight.confidence]}
        </p>
        {relevance.assessment && <p>{relevance.assessment.confidence_basis}</p>}
        {insight.data_gaps.length > 0 && <h3>Предпосылки и ограничения</h3>}
        {insight.data_gaps.length > 0 && (
          <ul className="insight-gaps">
            {insight.data_gaps.map((g) => <li key={g}>{g}</li>)}
          </ul>
        )}
        {SOURCE_GROUPS.map((group) => {
          const items = insight.sources.filter((s) => s.type === group.type)
          if (items.length === 0) return null
          return (
            <div key={group.type} className="sources">
              <h3 className="sources__title">{group.title}</h3>
              <ol className="sources__list">
                {items.map((s) => (
                  <SourceItem key={s.id} source={s} n={sourceIndex.get(s.id)} active={activeSource === s.id} />
                ))}
              </ol>
            </div>
          )
        })}
      </Block>

      <TracePanel token={user.token} insightId={insight.id} />

      <InsightChat
        chat={chat}
        open={chatOpen}
        onOpen={openChat}
        onClose={closeChat}
        title={insight.event.title}
        suggestions={insight.actions.filter((a) => a.action_type === 'question').map((a) => a.text)}
        sourceIndex={sourceIndex}
        activeSource={activeSource}
        onSource={showSource}
      />
    </>
  )
}

const STATUS_TEXT = {
  loading: 'Загружаем карточку…',
  missing: 'Карточка не найдена: возможно, её скрыли или она устарела.',
  error: 'Не удалось загрузить карточку. Попробуйте обновить страницу.',
}

export default function InsightPage({ user, insightId, onBack, onSessionExpired }) {
  const { status, insight } = useInsight(user, insightId, onSessionExpired)

  return (
    <main className="content insight-page">
      <button type="button" className="profile__back" onClick={onBack}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M15 5l-7 7 7 7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        Назад
      </button>
      {status === 'ready'
        ? <InsightBody key={insight.id} user={user} insight={insight} onSessionExpired={onSessionExpired} />
        : <p className="insights__empty">{STATUS_TEXT[status]}</p>}
    </main>
  )
}
