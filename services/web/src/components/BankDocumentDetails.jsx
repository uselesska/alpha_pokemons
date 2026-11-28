import { useEffect, useState } from 'react'
import { api } from '../shared/api/client.js'
import SourceLink from './SourceLink.jsx'

const REVIEW = {
  manual_transcription: 'Цитата вручную выписана со страницы оригинала.',
  matched_manual_transcription: 'Цитата сверена с ручной расшифровкой страницы.',
  ocr_visual_comparison: 'Текст распознан со скана. Цитата сверена с изображением страницы.',
  ocr_ai_visual_comparison: 'Текст распознан со скана. Сверка цитаты с изображением страницы выполнена с помощью AI.',
}
const ASSERTION = {
  occurred: 'Факт, сообщённый в обзоре',
  forecast: 'Прогноз банка',
  opinion: 'Оценка банка',
}

export default function BankDocumentDetails({ source, token, quote }) {
  const { id, date, page, review_method, assertion_status } = source.bank_document
  const reviewText = review_method === 'matched_manual_transcription' && quote !== source.excerpt
    ? null
    : REVIEW[review_method]
  const [availability, setAvailability] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  let officialUrl
  if (source.url && !source.url.includes('.invalid/')) {
    try {
      const url = new URL(source.url)
      if (url.protocol === 'https:' || url.protocol === 'http:') {
        url.hash = `page=${page}`
        officialUrl = url.href
      }
    } catch {
      // For old cards with an invalid URL, try the authenticated endpoint.
    }
  }
  const available = availability?.id === id && availability.token === token
    ? availability.available
    : null

  useEffect(() => {
    if (officialUrl || !token) return
    const controller = new AbortController()
    const checked = (available) => {
      if (!controller.signal.aborted) setAvailability({ id, token, available })
    }
    api.checkBankPDF(token, id, controller.signal).then(() => checked(true), () => checked(false))
    return () => controller.abort()
  }, [id, officialUrl, token])

  const label = `Открыть PDF · стр. ${page}`

  async function openPDF() {
    setError('')
    const tab = window.open('about:blank', '_blank')
    if (!tab) {
      setError('Браузер заблокировал открытие новой вкладки.')
      return
    }
    tab.opener = null
    setLoading(true)
    try {
      const pdf = await api.bankPDF(token, id)
      if (!tab.closed) {
        const url = URL.createObjectURL(pdf)
        tab.location.replace(`${url}#page=${page}`)
        window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
      }
    } catch {
      tab.close()
      setAvailability({ id, token, available: false })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="claim__bank-document">
      <p>{source.title} · {date} · стр. {page}</p>
      {ASSERTION[assertion_status] && <p>{ASSERTION[assertion_status]}</p>}
      {quote && <blockquote className="source__excerpt">{quote}</blockquote>}
      <p>{reviewText ?? 'Способ сверки этой выдержки не указан.'}</p>
      {officialUrl ? (
        <SourceLink href={officialUrl}>{label}</SourceLink>
      ) : available ? (
        <button type="button" className="btn btn--soft btn--small" disabled={loading} onClick={openPDF}>
          {loading ? 'Открываем PDF…' : label}
        </button>
      ) : (!token || available === false) && <p>Оригинал PDF недоступен.</p>}
      {error && <p role="status">{error}</p>}
    </div>
  )
}
