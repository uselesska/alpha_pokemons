import { useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import fixture from '../../../../contracts/fixtures/insights/U_9000001__key_rate.json'
import { InsightBody } from './InsightPage.jsx'
import '../index.css'
import './CabinetPage.css'

const insight = {
  ...fixture,
  impact: {
    ...fixture.impact,
    basis: 'Последствия связаны с основной деятельностью компании. Связь условная.',
  },
  relevance: {
    ...fixture.relevance,
    score: 0.87,
    assessment: {
      decision: 'supported_conditional',
      confidence_basis: 'В профиле есть признаки кредитов и лизинга. Влияние ставки зависит от условий конкретных договоров.',
      limitation: 'Тип ставки и условия пересмотра платежей по договорам требуют подтверждения.',
      factors: [
        { code: 'company', label: 'Связь с профилем компании', points: 35, max_points: 40 },
        { code: 'evidence', label: 'Данные из источников', points: 30, max_points: 30 },
        { code: 'mechanism', label: 'Механизм влияния', points: 22, max_points: 30 },
      ],
    },
  },
}

export default function InsightLayoutPrototype() {
  const dialog = useRef(null)
  const [action, setAction] = useState('')

  const showSampleAction = (title) => {
    setAction(title)
    dialog.current.showModal()
  }

  return (
    <main className="insight-page prototype-content">
      <InsightBody user={{}} insight={insight} preview onPreviewAction={showSampleAction} />
      <dialog className="prototype-dialog" ref={dialog}>
        <h2>{action}</h2>
        <p>В макете показано расположение кнопки. Для этого действия нужен рабочий кабинет.</p>
        <form method="dialog"><button className="btn btn--soft" type="submit">Закрыть</button></form>
      </dialog>
    </main>
  )
}

createRoot(document.getElementById('root')).render(<InsightLayoutPrototype />)
