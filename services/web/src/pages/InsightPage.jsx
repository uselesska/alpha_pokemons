import { lazy, Suspense, useCallback, useEffect, useEffectEvent, useId, useState } from 'react'
import AiDisclaimer from '../components/AiDisclaimer.jsx'
import { api } from '../shared/api/client.js'
import { LEVEL, impactLabel, dateFormat, distinctGaps, impactTags, profileLabel, relevanceExplanation } from "../shared/lib/insight.js"
import RelevanceScore from '../components/RelevanceScore.jsx'
import Claim from '../components/Claim.jsx'
import InsightChat from '../components/InsightChat.jsx'
import useAsk from '../shared/lib/useAsk.js'
import SourceItem from '../components/SourceItem.jsx'
import InsightFeedback from '../components/InsightFeedback.jsx'
import './InsightPage.css'

const TracePanel = lazy(() => import('../components/TracePanel.jsx'))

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

function Block({ title, mod, children }) {
  return (
    <section className={`insight-block${mod ? ` insight-block--${mod}` : ''}`}>
      <h2 className="insight-block__title">{title}</h2>
      {children}
    </section>
  )
}

// Легенда меток: жюри и пользователь сразу видят, что карточка разделяет факт, позицию банка и вывод AI.
const LEGEND = [
  { kind: 'fact', label: 'Факт', text: 'подтверждено источником' },
  { kind: 'alfa', label: 'Позиция Альфа-Банка', text: 'аналитика банка' },
  { kind: 'ai', label: 'Вывод AI', text: 'вывод модели по данным компании' },
]

function Consequences({ title, items, mod, ...claimProps }) {
  return (
    <div className={`consequences consequences--${mod}`}>
      <h3 className="consequences__title">{title}</h3>
      {items.length > 0 ? (
        <ul className="claims">
          {items.map((c, i) => (
            <Claim key={i} claim={c} {...claimProps}>
              <p className="claim__meta">
                Значимость {LEVEL[c.level]}
                {c.horizon && `, проявится ${c.horizon === 'short' ? 'в течение' : 'через'} ${HORIZON[c.horizon]}`}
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

// preview — карточка из проверки новости администратором: её нет среди карточек компании,
// поэтому чат, трасса и оценка (эндпоинты /insights/{id}/...) для неё не работают и скрыты.
export function InsightBody({ user, insight, onSessionExpired, preview = false }) {
  const gaps = distinctGaps(insight.data_gaps)
  const [gapsExpanded, setGapsExpanded] = useState(false)
  const moreGapsId = useId()
  const [activeSource, setActiveSource] = useState(null)
  const [chatOpen, setChatOpen] = useState(false)
  const [traceOpen, setTraceOpen] = useState(null)
  const closeTrace = useCallback(() => setTraceOpen(false), [])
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
    // Трасса закрывает страницу целиком — сворачиваем её, чтобы источник было видно.
    if (traceOpen) setTraceOpen(false)
    if (fullScreenChat()) setChatOpen(false)
    document.getElementById(`src-${sid}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  const claimProps = {
    sourceIndex,
    onSource: showSource,
    sourcesById: new Map(insight.sources.map((source) => [source.id, source])),
    token: user.token,
  }
  const { relevance } = insight
  const explanation = relevanceExplanation(relevance, insight.why_it_matters)
  const explanationInClaims = insight.why_it_matters.some((claim) => claim.text.trim() === explanation)

  return (
    <>
      <header className="insight-head">
        <div className="insight-head__meta">
          {impactTags(insight.impact.direction).map((tag) => (
            <span key={tag.className} className={`tag ${tag.className}`}>{tag.label}</span>
          ))}
          <span className="insight-head__level" title={insight.impact.basis}>{impactLabel(insight.impact)}</span>
          <span className="insight-head__date">{dateFormat.format(new Date(insight.event.published_at))}</span>
        </div>
        <h1 className="page-title">{insight.headline}</h1>
        {insight.impact.basis && <p>{insight.impact.basis}</p>}
        <RelevanceScore relevance={relevance} />
        {!preview && (
          <div className="insight-head__actions">
            <button type="button" className="btn btn--primary" onClick={openChat}>Спросить по карточке</button>
            <button type="button" className="btn btn--soft" onClick={() => setTraceOpen(true)}>Как получен вывод</button>
          </div>
        )}

        <ul className="insight-legend" aria-label="Метки утверждений">
          {LEGEND.map((l) => (
            <li key={l.kind} className="insight-legend__item">
              <span className={`claim-kind claim-kind--${l.kind}`}>{l.label}</span>
              {l.text}
            </li>
          ))}
        </ul>

        <AiDisclaimer />

        <div className="insight-why">
          <h2 className="insight-why__label">Почему вы это видите</h2>
          {explanation && !explanationInClaims && <p className="insight-why__text">{explanation}</p>}
          {relevance.matched_features.length > 0 && (
            <div className="insight-why__chips">
              {relevance.matched_features.map((f) => <span key={f.ref} className="profile-chip">{profileLabel(f.ref, f.label)}</span>)}
            </div>
          )}
        </div>
      </header>

      <Block title="Что произошло">
        <p className="insight-block__lead">{insight.event.title}</p>
        <ul className="claims">
          {insight.event.facts.map((c, i) => <Claim key={i} claim={c} {...claimProps} />)}
        </ul>
      </Block>

      <Block title="Почему это важно вам">
        <ul className="claims">
          {insight.why_it_matters.map((c, i) => <Claim key={i} claim={c} {...claimProps} />)}
        </ul>
      </Block>

      <Block title="Последствия">
        <div className="consequences-grid">
          <Consequences title="Риски" mod="risk" items={insight.risks} {...claimProps} />
          <Consequences title="Возможности" mod="opportunity" items={insight.opportunities} {...claimProps} />
        </div>
      </Block>

      <Block title="Что можно сделать">
        <ul className="claims">
          {insight.actions.map((c, i) => (
            <Claim key={i} claim={c} {...claimProps}>
              <p className="claim__meta">
                {ACTION_TYPE[c.action_type]}
                {c.bank_product && (
                  <span className="claim__product">Продукт банка: {BANK_PRODUCTS[c.bank_product] ?? c.bank_product}</span>
                )}
                {c.action_type === 'question' && !preview && (
                  <button
                    type="button"
                    className="btn btn--dark btn--small claim__ask"
                    disabled={chat.running}
                    onClick={() => askAbout(c.text)}
                  >
                    Спросить агента
                  </button>
                )}
              </p>
            </Claim>
          ))}
        </ul>
      </Block>

      <Block mod="bank" title="Как это оценивает Альфа-Банк">
        {insight.bank_view.length > 0 ? (
          <ul className="claims">
            {insight.bank_view.map((c, i) => <Claim key={i} claim={c} {...claimProps} />)}
          </ul>
        ) : (
          <p className="insight-block__empty">По этому событию у аналитиков банка пока нет позиции.</p>
        )}
      </Block>

      <Block title="На чём основан вывод">
        <div className="insight-basis">
          <p className="insight-block__lead">
            Уверенность в выводе: {LEVEL[insight.confidence]}
          </p>
          {!preview && (
            <button type="button" className="btn btn--soft btn--small" onClick={() => setTraceOpen(true)}>
              Как получен вывод
            </button>
          )}
        </div>
        {relevance.assessment && <p>{relevance.assessment.confidence_basis}</p>}
        {gaps.length > 0 && (
          <>
            <h3>Предпосылки и ограничения</h3>
            <p>Условия, на которых основан вывод, и данные, которых не хватило для анализа.</p>
            <div className="insight-gaps">
              <ul>{gaps.slice(0, 2).map((gap, index) => <li key={index}>{gap}</li>)}</ul>
              {gaps.length > 2 && (
                <>
                  <ul id={moreGapsId} className="insight-gaps__extra" hidden={!gapsExpanded}>
                    {gapsExpanded && gaps.slice(2).map((gap, index) => <li key={index}>{gap}</li>)}
                  </ul>
                  <button
                    type="button"
                    className="insight-gaps__more"
                    aria-expanded={gapsExpanded}
                    aria-controls={moreGapsId}
                    onClick={() => setGapsExpanded((expanded) => !expanded)}
                  >
                    {gapsExpanded ? 'Свернуть' : 'Подробнее'}
                  </button>
                </>
              )}
            </div>
          </>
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

      {!preview && (
        <>
          <InsightFeedback user={user} insightId={insight.id} onSessionExpired={onSessionExpired} />

          {traceOpen !== null && (
            <Suspense fallback={<p role="status">Загружаем ход анализа…</p>}>
              <TracePanel
                user={user}
                insightId={insight.id}
                open={traceOpen}
                onClose={closeTrace}
                sourceIndex={sourceIndex}
                onSource={showSource}
                onSessionExpired={onSessionExpired}
              />
            </Suspense>
          )}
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
      )}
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
      <button type="button" className="page-back" onClick={onBack}>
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
