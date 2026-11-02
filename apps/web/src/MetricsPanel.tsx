import type { HeadlineMetrics, ScenarioKey } from './scenarios'

type Props = {
  scenario: ScenarioKey
  metrics: HeadlineMetrics | null // null: this scenario has not been computed
}

function formatSeconds(value: number | null): string {
  return value === null ? '—' : `${Math.round(value)} s`
}

function formatRate(value: number | null): string {
  return value === null ? '—' : `${Math.round(value * 100)}%`
}

// The first answer to "what happened": completed trips, mean time, P90 (brief §10.3).
export default function MetricsPanel({ scenario, metrics }: Props) {
  const cards = [
    { label: 'Завършени пътувания', value: formatRate(metrics?.completionRate ?? null) },
    { label: 'Средно време', value: formatSeconds(metrics?.meanTimeS ?? null) },
    {
      label: 'P90 време',
      hint: '9 от 10 пътувания пристигат за това време или по-бързо',
      value: formatSeconds(metrics?.p90TimeS ?? null),
    },
  ]

  return (
    <section className="metrics" aria-label={`Показатели за сценарий ${scenario}`}>
      {cards.map((card) => (
        <div key={card.label} className="float-card metric" title={card.hint}>
          <span className="metric-label">{card.label}</span>
          <span className="metric-value">{card.value}</span>
        </div>
      ))}
      {metrics === null && (
        <p className="float-card metric-empty">Сценарий {scenario} още не е изчислен.</p>
      )}
    </section>
  )
}
