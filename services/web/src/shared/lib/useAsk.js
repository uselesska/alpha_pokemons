import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'

// Один вопрос за раз с этого входа (сервер отвечает 429 ask_in_progress на второй; другие ноутбуки под тем же
// аккаунтом не мешают). Поток прерываем при уходе со страницы.
export default function useAsk(user, insightId, onSessionExpired) {
  const [messages, setMessages] = useState([])
  const ctrlRef = useRef(null)
  const running = messages.at(-1)?.status === 'running'

  useEffect(() => () => ctrlRef.current?.abort(), [])

  const patchLast = (fn) => setMessages((ms) => [...ms.slice(0, -1), fn(ms.at(-1))])

  const onEvent = (ev) => {
    switch (ev.type) {
      case 'step':
        patchLast((m) => {
          const steps = m.steps.filter((s) => s.seq !== ev.seq)
          return { ...m, steps: [...steps, ev].sort((a, b) => a.seq - b.seq) }
        })
        break
      case 'answer':
        patchLast((m) => ({ ...m, answer: ev }))
        break
      case 'error':
        patchLast((m) => ({ ...m, error: ev.message }))
        break
      default: // run_started, done
    }
  }

  const send = (raw) => {
    const question = raw.trim()
    if (!question || running) return
    const ctrl = new AbortController()
    ctrlRef.current = ctrl
    setMessages((ms) => [...ms, { id: ms.length, question, askedAt: new Date(), steps: [], status: 'running' }])
    api.ask(user.token, insightId, question, { signal: ctrl.signal, onEvent })
      .then(() => patchLast((m) => ({
        ...m,
        status: 'done',
        doneAt: new Date(),
        error: m.error ?? (m.answer ? undefined : 'Агент не прислал ответ'),
      })))
      .catch((err) => {
        if (err.name === 'AbortError') return
        if (err.status === 401) {
          onSessionExpired()
          return
        }
        patchLast((m) => ({ ...m, status: 'done', doneAt: new Date(), error: err.message }))
      })
  }

  return { messages, running, send }
}
