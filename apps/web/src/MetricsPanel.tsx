import {
  ALL_GROUPS,
  qualityReasons,
  type GroupChange,
  type GroupMetrics,
  type ScenarioResult,
} from './comparison'
import type { ScenarioKey } from './scenarios'
import TripAccounting from './TripAccounting'

type Props = {
  scenario: ScenarioKey
  result: ScenarioResult | undefined // undefined: this scenario has not been computed
  base: ScenarioResult | undefined // what "change" is measured against (A)
  changes: Record<string, GroupChange> | undefined
}

const MINUS = '−'

function seconds(value: number | null): string {
  return value === null ? '—' : `${Math.round(value)} сек`
}

function signedSeconds(value: number): string {
  const rounded = Math.round(value)
  return `${rounded > 0 ? '+' : rounded < 0 ? MINUS : ''}${Math.abs(rounded)} сек`
}

function signedPoints(rate: number): string {
  const points = Math.round(rate * 100)
  return `${points > 0 ? '+' : points < 0 ? MINUS : ''}${Math.abs(points)} п.п.`
}

// Longer times and fewer completed trips are worse; colour follows the legend.
function tone(value: number | null, higherIsWorse: boolean): string {
  if (value === null || Math.round(value * 100) === 0) return 'delta'
  return (value > 0) === higherIsWorse ? 'delta delta-worse' : 'delta delta-better'
}

function Delta({ change, field, base }: {
  change: GroupChange | undefined
  field: 'mean_time_change' | 'p90_time_change' | 'completion_rate_change'
  base: string
}) {
  if (!change || 'note' in change) return null
  const value = change[field]
  if (value === null) return <span className="delta">няма с какво да се сравни</span>
  const isRate = field === 'completion_rate_change'
  return (
    <span className={tone(value, !isRate)}>
      {isRate ? signedPoints(value) : signedSeconds(value)} спрямо {base}
    </span>
  )
}

function GroupRow({ name, metrics, change }: {
  name: string
  metrics: GroupMetrics
  change: GroupChange | undefined
}) {
  const meanChange = change && !('note' in change) ? change.mean_time_change : null
  return (
    <li className="group-row">
      <span className="group-name">{name}</span>
      <span>{metrics.arrived} от {metrics.expected}</span>
      <span className={meanChange === null ? 'delta' : tone(meanChange, true)}>
        {meanChange === null ? seconds(metrics.mean_time) : signedSeconds(meanChange)}
      </span>
    </li>
  )
}

// The first answer to "what happened": completed trips, mean time, P90 (brief §10.3).
export default function MetricsPanel({ scenario, result, base, changes }: Props) {
  if (!result) {
    return (
      <section className="metrics" aria-label={`Показатели за сценарий ${scenario}`}>
        <p className="float-card metric-empty">Сценарий {scenario} още не е изчислен.</p>
      </section>
    )
  }

  const all = result.metrics[ALL_GROUPS]
  const allChange = changes?.[ALL_GROUPS]
  const baseKey = base?.key ?? 'A'
  const reasons = qualityReasons(all, result.teleports)
  const differentTrips = allChange && !('note' in allChange) && !allChange.same_trips_completed
  const groups = Object.entries(result.metrics).filter(([name]) => name !== ALL_GROUPS)

  return (
    <section className="metrics" aria-label={`Показатели за сценарий ${scenario}`}>
      <div className="float-card metric">
        <span className="metric-label">Завършени пътувания</span>
        <span className="metric-value">
          {all.arrived} <span className="metric-unit">от {all.expected}</span>
        </span>
        <Delta change={allChange} field="completion_rate_change" base={baseKey} />
      </div>
      <div className="float-card metric">
        <span className="metric-label">Средно време</span>
        <span className="metric-value">{seconds(all.mean_time)}</span>
        <Delta change={allChange} field="mean_time_change" base={baseKey} />
      </div>
      <div className="float-card metric" title="9 от 10 пътувания пристигат за това време или по-бързо">
        <span className="metric-label">P90 време</span>
        <span className="metric-value">{seconds(all.p90_time)}</span>
        <Delta change={allChange} field="p90_time_change" base={baseKey} />
      </div>

      {differentTrips && (
        <p className="float-card metric-note">
          Завършилите пътувания не са едни и същи в {baseKey} и {scenario}. Сравнявай времената внимателно.
        </p>
      )}

      <div className={`float-card quality ${reasons.length ? 'quality-failed' : 'quality-passed'}`}>
        {reasons.length ? (
          <>
            <strong>Не се препоръчва</strong>
            <ul>{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          </>
        ) : (
          <strong>Минава проверката за качество</strong>
        )}
      </div>

      <TripAccounting metrics={all} />

      {groups.length > 0 && (
        <div className="float-card groups">
          <span className="metric-label">По групи (откъде → докъде)</span>
          <ul>
            {groups.map(([name, metrics]) => (
              <GroupRow key={name} name={name} metrics={metrics} change={changes?.[name]} />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
