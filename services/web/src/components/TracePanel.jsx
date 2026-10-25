import { useEffect, useState } from 'react'
import { api } from '../shared/api/client.js'

export default function TracePanel({ token, insightId }) {
  const [opened, setOpened] = useState(false)
  const [result, setResult] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!opened) return
    const controller = new AbortController()
    api.trace(token, insightId, { signal: controller.signal })
      .then(setResult)
      .catch((error) => { if (error.name !== 'AbortError') setFailed(true) })
    return () => controller.abort()
  }, [opened, token, insightId])

  return (
    <section className="insight-block">
      <button type="button" className="profile__back" aria-expanded={opened} onClick={() => setOpened(!opened)}>
        Как получен вывод
      </button>
      {opened && !result && !failed && <p role="status">Загружаем этапы проверки…</p>}
      {opened && failed && <p role="alert">Не удалось загрузить этапы проверки.</p>}
      {opened && result && <ol>{result.steps.map((step) => <li key={step.seq}>{step.summary ?? step.name}</li>)}</ol>}
    </section>
  )
}
