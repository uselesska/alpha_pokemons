import { useEffect, useRef, useState } from 'react'
import Claim from './Claim.jsx'
import SourceItem from './SourceItem.jsx'
import './InsightChat.css'

const MAX_QUESTION = 1000

// Шаги агента по-человечески; незнакомое имя — подпись по стадии.
const STEP_NAMES = {
  plan: 'Составляет план ответа',
  get_event_facts: 'Смотрит факты события',
  get_company_profile: 'Смотрит профиль компании',
  get_counterparty_exposure: 'Смотрит граф платежей',
  search_alfa_research: 'Ищет в аналитике Альфа-Банка',
  search_news: 'Ищет в новостях',
  draft_answer: 'Пишет черновик ответа',
  critic: 'Критик проверяет ответ',
  revise: 'Исправляет замечания критика',
}
const STAGE_NAMES = {
  plan: 'План', tool: 'Инструмент', llm: 'Модель', draft: 'Черновик', critic: 'Критик', revise: 'Исправление', final: 'Ответ',
}

const OUTCOME_TEXT = {
  insufficient_data: 'Данных для полного ответа не хватило.',
  out_of_scope: 'Вопрос не о событии и бизнесе компании — на такие я не отвечаю.',
}

// Подсказки на случай, если в карточке нет действий-вопросов.
const DEFAULT_SUGGESTIONS = [
  'Что это значит для наших поставщиков?',
  'Как это повлияет на денежный поток в ближайший квартал?',
]

const timeFormat = new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' })

function AgentAvatar({ size = 40 }) {
  return (
    <span className="tg-avatar" style={{ width: size, height: size }} aria-hidden="true">
      <svg width={size * 0.5} height={size * 0.5} viewBox="0 0 24 24" fill="none">
        <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" fill="currentColor" />
        <path d="M18.5 15l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2z" fill="currentColor" />
      </svg>
    </span>
  )
}

function StepIcon({ status }) {
  if (status === 'running') return <span className="tg-step__icon tg-step__icon--running" aria-label="Выполняется" />
  const mark = { ok: '✓', error: '!', skipped: '–' }[status] ?? '·'
  return <span className={`tg-step__icon tg-step__icon--${status}`} aria-hidden="true">{mark}</span>
}

function Steps({ steps, running }) {
  // Пока идёт прогон — шаги раскрыты; после ответа сворачиваются, чтобы не заслонять ответ.
  const [open, setOpen] = useState(null)
  const expanded = open ?? running
  if (steps.length === 0) return null
  return (
    <div className="tg-steps">
      <button type="button" className="tg-steps__toggle" aria-expanded={expanded} onClick={() => setOpen(!expanded)}>
        {running ? 'Работаю над ответом' : 'Как я искал ответ'} · шагов: {steps.length}
        <span className={`tg-steps__chevron${expanded ? ' tg-steps__chevron--open' : ''}`} aria-hidden="true">›</span>
      </button>
      {expanded && (
        <ol className="tg-steps__list">
          {steps.map((s) => (
            <li key={s.seq} className="tg-step">
              <StepIcon status={s.status} />
              <div>
                <p className="tg-step__name">{STEP_NAMES[s.name] ?? `${STAGE_NAMES[s.stage] ?? s.stage}: ${s.name}`}</p>
                {s.summary && <p className="tg-step__summary">{s.summary}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

function Answer({ answer, sourceIndex, activeSource, onSource }) {
  // Новые источники ответа нумеруем после источников карточки.
  const index = new Map(sourceIndex)
  answer.sources.forEach((s) => index.set(s.id, index.size + 1))

  return (
    <>
      {OUTCOME_TEXT[answer.outcome] && <p className="tg-answer__outcome">{OUTCOME_TEXT[answer.outcome]}</p>}
      {answer.claims.length > 0 && (
        <ul className="claims">
          {answer.claims.map((c, i) => <Claim key={i} claim={c} sourceIndex={index} onSource={onSource} />)}
        </ul>
      )}
      {answer.data_gaps.length > 0 && (
        <ul className="tg-answer__gaps">
          {answer.data_gaps.map((g) => <li key={g}>{g}</li>)}
        </ul>
      )}
      {answer.sources.length > 0 && (
        <div className="sources">
          <p className="sources__title">Новые источники</p>
          <ol className="sources__list">
            {answer.sources.map((s) => (
              <SourceItem key={s.id} source={s} n={index.get(s.id)} active={activeSource === s.id} />
            ))}
          </ol>
        </div>
      )}
    </>
  )
}

function Bubble({ out, time, children, wide }) {
  return (
    <div className={`tg-row${out ? ' tg-row--out' : ''}`}>
      <div className={`tg-bubble${out ? ' tg-bubble--out' : ''}${wide ? ' tg-bubble--wide' : ''}`}>
        {children}
        {time && <span className="tg-bubble__time">{timeFormat.format(time)}{out && ' ✓✓'}</span>}
      </div>
    </div>
  )
}

function Typing() {
  return (
    <span className="tg-typing" aria-label="Агент печатает">
      <span /><span /><span />
    </span>
  )
}

// Панель чата в стиле Telegram. Закрытой показывает плавающую плашку «Спросить по карточке».
export default function InsightChat({ chat, open, onOpen, onClose, title, suggestions, sourceIndex, activeSource, onSource }) {
  const [draft, setDraft] = useState('')
  const { messages, running, send } = chat
  const hints = suggestions.length > 0 ? suggestions : DEFAULT_SUGGESTIONS
  const scrollRef = useRef(null)
  const inputRef = useRef(null)

  // Новые шаги и ответы — прокручиваем вниз, как в мессенджере.
  useEffect(() => {
    if (!open) return
    const el = scrollRef.current
    el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [messages, open])

  useEffect(() => {
    if (!open) return
    inputRef.current?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  const submit = (e) => {
    e.preventDefault()
    if (running || !draft.trim()) return
    send(draft)
    setDraft('')
  }

  if (!open) {
    return (
      <button type="button" className="tg-fab" onClick={onOpen}>
        <AgentAvatar size={32} />
        <span className="tg-fab__text">Спросить по карточке</span>
        {running && <span className="tg-fab__dot" aria-label="Агент отвечает" />}
      </button>
    )
  }

  return (
    <aside className="tg-panel" role="dialog" aria-label="Чат по карточке">
      <header className="tg-head">
        <AgentAvatar />
        <div className="tg-head__text">
          <p className="tg-head__name">AI-аналитик Альфа-Банка</p>
          <p className={`tg-head__status${running ? ' tg-head__status--busy' : ''}`}>
            {running ? 'печатает…' : title}
          </p>
        </div>
        <button type="button" className="tg-head__close" aria-label="Свернуть чат" onClick={onClose}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </button>
      </header>

      <div className="tg-messages" ref={scrollRef}>
        <p className="tg-service">Ответы с метками «Факт», «Позиция Альфа-Банка» и «Вывод AI»</p>

        <Bubble>
          <p className="tg-text">
            Здравствуйте! Я разберу эту новость под вашу компанию: уточню детали или посмотрю
            в другом разрезе — по данным компании, новостям и аналитике Альфа-Банка.
          </p>
        </Bubble>
        {messages.length === 0 && (
          <div className="tg-hints">
            {hints.map((q) => (
              <button key={q} type="button" className="tg-hint" disabled={running} onClick={() => send(q)}>{q}</button>
            ))}
          </div>
        )}

        {messages.map((m) => (
          <div key={m.id} className="tg-turn">
            <Bubble out time={m.askedAt}>
              <p className="tg-text">{m.question}</p>
            </Bubble>
            {(m.steps.length > 0 || m.status === 'running') && (
              <Bubble wide>
                <Steps steps={m.steps} running={m.status === 'running'} />
                {m.status === 'running' && <Typing />}
              </Bubble>
            )}
            {m.answer && (
              <Bubble wide time={m.doneAt}>
                <Answer answer={m.answer} sourceIndex={sourceIndex} activeSource={activeSource} onSource={onSource} />
              </Bubble>
            )}
            {m.error && (
              <Bubble time={m.doneAt}>
                <p className="tg-text tg-text--error">{m.error}</p>
              </Bubble>
            )}
          </div>
        ))}
      </div>

      <form className="tg-input" onSubmit={submit}>
        <textarea
          ref={inputRef}
          className="tg-input__field"
          rows={1}
          maxLength={MAX_QUESTION}
          placeholder="Сообщение"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) submit(e)
          }}
        />
        <button type="submit" className="tg-input__send" aria-label="Отправить" disabled={running || !draft.trim()}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M3.4 20.4l17.4-7.5c.8-.4.8-1.5 0-1.9L3.4 3.6c-.7-.3-1.4.3-1.3 1l1.2 6.1L13 12l-9.7 1.3-1.2 6.1c-.1.7.6 1.3 1.3 1z" fill="currentColor" />
          </svg>
        </button>
      </form>
    </aside>
  )
}
