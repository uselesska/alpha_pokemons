import RelevanceScore from '../components/RelevanceScore.jsx'
import { lazy, Suspense, useCallback, useEffect, useEffectEvent, useId, useState } from 'react'
import { api } from '../shared/api/client.js'
import { LEVEL, distinctGaps, evidenceText, insightTextKey, relevanceExplanation } from '../shared/lib/insight.js'
import InsightMeta from '../components/InsightMeta.jsx'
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
    api.insight(user.token, id, { signal: ctrl.signal, groupCompany: user.groupCompany })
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
  }, [key, user.token, user.groupCompany, id])

  if (state.key !== key) return { status: 'loading' }
  return state
}

function Block({ title, id, mod, children }) {
  return (
    <section className={mod ? `insight-block insight-block--${mod}` : 'insight-block'}>
      <h2 className="insight-block__title" id={id} tabIndex={id ? -1 : undefined}>{title}</h2>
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
          {items.map((c, i) => {
            const level = c.level !== 'unknown' && LEVEL[c.level]
            const horizon = c.horizon && `${c.horizon === 'short' ? 'в течение' : 'через'} ${HORIZON[c.horizon]}`
            return (
              <Claim key={i} claim={c} {...claimProps}>
                {(level || horizon) && (
                  <p className="claim__meta">
                    {level && `Значимость ${level}`}
                    {horizon && `${level ? ', проявится' : 'Проявится'} ${horizon}`}
                  </p>
                )}
              </Claim>
            )
          })}
        </ul>
      ) : (
        <p className="insight-block__empty">Не выявлено.</p>
      )}
    </div>
  )
}

// Чат на телефоне закрывает всю страницу: чтобы показать источник, его приходится свернуть.
const fullScreenChat = () => window.matchMedia('(max-width: 640px)').matches
const SOURCES_ID = 'insight-sources'

function focusEvidence(id) {
  const target = document.getElementById(id)
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: 'center' })
}

function evidenceFragment() {
  try {
    return decodeURIComponent(window.location.hash.slice(1))
  } catch {
    return ''
  }
}

// preview — карточка из проверки новости администратором: её нет среди карточек компании,
// поэтому чат, трасса и оценка (эндпоинты /insights/{id}/...) для неё не работают и скрыты.
export function InsightBody({ user, insight, onSessionExpired, preview = false, initiallyOpenChat = false }) {
  const gaps = distinctGaps(insight.data_gaps)
  const [gapsExpanded, setGapsExpanded] = useState(false)
  const titleId = useId()
  const moreGapsId = useId()
  const [activeSource, setActiveSource] = useState(null)
  useEffect(() => {
    let frame
    const followAnchor = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const id = evidenceFragment()
        const source = insight.sources.find(({ id: sourceId }) => id === `src-${sourceId}`)
        setActiveSource(source?.id ?? null)
        if (source || id === SOURCES_ID) focusEvidence(id)
      })
    }
    followAnchor()
    window.addEventListener('hashchange', followAnchor)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('hashchange', followAnchor)
    }
  }, [insight.sources])
  const [chatOpen, setChatOpen] = useState(initiallyOpenChat)
  const [traceOpen, setTraceOpen] = useState(null)
  const closeTrace = useCallback(() => setTraceOpen(false), [setTraceOpen])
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
    if (!sourceIndex.has(sid)) return
    setActiveSource(sid)
    // Трасса закрывает страницу целиком — сворачиваем её, чтобы источник было видно.
    if (traceOpen) setTraceOpen(false)
    if (fullScreenChat()) setChatOpen(false)
    const id = `src-${sid}`
    if (evidenceFragment() === id) requestAnimationFrame(() => focusEvidence(id))
    else window.location.hash = encodeURIComponent(id)
  }
  const claimProps = {
    sourceIndex,
    onSource: showSource,
    sourcesById: new Map(insight.sources.map((source) => [source.id, source])),
    token: user.token,
    inlineOrigin: true,
  }
  const { relevance } = insight
  const headlineKey = insightTextKey(insight.headline)
  const eventTitleKey = insightTextKey(insight.event.title)
  const showEventTitle = eventTitleKey && eventTitleKey !== headlineKey
    && !insight.event.facts.some((fact) => insightTextKey(evidenceText(fact.text)) === eventTitleKey)
  const relevanceNote = insight.impact.basis?.trim()
    || relevanceExplanation(relevance, insight.why_it_matters?.filter((claim) => claim.kind !== 'alfa_view'))

  return (
    <>
      <article className="insight-article" aria-labelledby={titleId}>
        <div className="insight-panel">
          <header className="insight-head">
            <InsightMeta impact={insight.impact} publishedAt={insight.event.published_at} bankView={insight.bank_view.length > 0} showStrength />
            <h1 id={titleId} className="page-title">{insight.headline}</h1>
            <div className="insight-head__relevance">
              {relevanceNote && <p>{relevanceNote}</p>}
              <RelevanceScore relevance={relevance} />
            </div>
          </header>

          <Block title="Что произошло">
            {showEventTitle && <p className="insight-block__lead">{insight.event.title}</p>}
            <ul className="claims">
              {insight.event.facts.map((c, i) => (
                <Claim key={i} claim={c} omitText={insightTextKey(evidenceText(c.text)) === headlineKey} {...claimProps} />
              ))}
            </ul>
            <div className="insight-head__actions" role="group" aria-label="Действия с карточкой">
              {!preview && (
                <>
                  {!user.group && (
                    <button type="button" className="btn btn--primary" onClick={openChat}>
                      Спросить по карточке
                    </button>
                  )}
                  <button type="button" className="btn btn--soft" onClick={() => setTraceOpen(true)}>
                    Как получен вывод
                  </button>
                </>
              )}
              {insight.sources.length > 0 && (
                <a
                  className="btn btn--soft insight-head__anchor"
                  href={`#${SOURCES_ID}`}
                  onClick={() => {
                    if (evidenceFragment() === SOURCES_ID) focusEvidence(SOURCES_ID)
                  }}
                >
                  К источникам
                </a>
              )}
            </div>
          </Block>

          <Block title="Последствия">
            <div className="consequences-list">
              <Consequences title="Риски" mod="risk" items={insight.risks} {...claimProps} />
              <Consequences title="Возможности" mod="opportunity" items={insight.opportunities} {...claimProps} />
            </div>
          </Block>
        </div>

        <Block title="Позиция Альфа-Банка" mod="bank">
          {insight.bank_view.length > 0 ? (
            <ul className="claims">
              {insight.bank_view.map((c, i) => <Claim key={i} claim={c} hideOrigin {...claimProps} />)}
            </ul>
          ) : (
            <p className="insight-block__empty">По этому событию у аналитиков банка пока нет позиции.</p>
          )}
        </Block>

        <div className="insight-panel">
          <Block title="Что можно сделать">
            <ul className="claims">
              {insight.actions.map((c, i) => (
                <Claim key={i} claim={c} {...claimProps}>
                  <p className="claim__meta">
                    {ACTION_TYPE[c.action_type]}
                    {c.bank_product && (
                      <span className="claim__product">Продукт банка: {BANK_PRODUCTS[c.bank_product] ?? c.bank_product}</span>
                    )}
                    {c.action_type !== 'scenario' && !preview && !user.group && (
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

          {gaps.length > 0 && (
            <Block title="Предпосылки и ограничения">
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
            </Block>
          )}
        </div>

        {insight.sources.length > 0 && (
          <Block title="Источники" id={SOURCES_ID}>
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
        )}
        {!preview && !user.group && <InsightFeedback user={user} insightId={insight.id} onSessionExpired={onSessionExpired} />}
      </article>

      {!preview && (
        <>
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
          {!user.group && <InsightChat
            token={user.token}
            cardSources={insight.sources}
            chat={chat}
            open={chatOpen}
            onOpen={openChat}
            onClose={closeChat}
            title={insight.event.title}
            suggestions={insight.actions.filter((a) => a.action_type !== 'scenario').map((a) => a.text)}
            sourceIndex={sourceIndex}
            onSource={showSource}
          />}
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

export default function InsightPage({ user, insightId, initiallyOpenChat, onBack, onSessionExpired }) {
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
        ? <InsightBody
          key={insight.id}
          user={user}
          insight={insight}
          initiallyOpenChat={initiallyOpenChat}
          onSessionExpired={onSessionExpired}
        />
        : <p className="insights__empty">{STATUS_TEXT[status]}</p>}
    </main>
  )
}
