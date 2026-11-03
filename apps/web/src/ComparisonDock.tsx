import {
  ALL_GROUPS,
  qualityReasons,
  type GroupChange,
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

function signed(value: number, unit: string): string {
  const rounded = Math.round(value)
  return `${rounded > 0 ? '+' : rounded < 0 ? MINUS : ''}${Math.abs(rounded)} ${unit}`
}

// Longer times and fewer completed trips are worse; colour follows the legend.
function tone(value: number | null, higherIsWorse: boolean): string {
  if (value === null || Math.round(value) === 0) return ''
  return (value > 0) === higherIsWorse ? 'worse' : 'better'
}

function changeOf(change: GroupChange | undefined) {
  return change && !('note' in change) ? change : undefined
}

// Ring showing the share of expected trips that arrived.
function CompletionGauge({ result, change, baseKey }: {
  result: ScenarioResult
  change: GroupChange | undefined
  baseKey: string
}) {
  const m = result.metrics[ALL_GROUPS]
  const share = m.expected ? m.arrived / m.expected : 0
  const radius = 34
  const circumference = 2 * Math.PI * radius
  const delta = changeOf(change)?.completion_rate_change ?? null
  const points = delta === null ? null : delta * 100

  return (
    <div className="glass dock-card gauge-card">
      <svg className="gauge" viewBox="0 0 84 84" aria-hidden="true">
        <circle className="gauge-track" cx="42" cy="42" r={radius} />
        <circle
          className={`gauge-value ${share < 1 ? 'worse' : 'better'}`}
          cx="42"
          cy="42"
          r={radius}
          strokeDasharray={`${share * circumference} ${circumference}`}
          transform="rotate(-90 42 42)"
        />
        <text x="42" y="47" textAnchor="middle">{Math.round(share * 100)}%</text>
      </svg>
      <div>
        <span className="dock-label">Завършени пътувания</span>
        <span className="dock-value">{m.arrived} <small>от {m.expected}</small></span>
        {points !== null && (
          <span className={`delta ${tone(points, false)}`}>{signed(points, 'п.п.')} спрямо {baseKey}</span>
        )}
      </div>
    </div>
  )
}

// One time metric as two bars: the base scenario and the selected one.
function TimeCompare({ label, hint, field, result, base, change }: {
  label: string
  hint?: string
  field: 'mean_time' | 'p90_time'
  result: ScenarioResult
  base: ScenarioResult | undefined
  change: GroupChange | undefined
}) {
  const value = result.metrics[ALL_GROUPS][field]
  const baseValue = base?.metrics[ALL_GROUPS][field] ?? null
  const delta = changeOf(change)?.[field === 'mean_time' ? 'mean_time_change' : 'p90_time_change'] ?? null
  const max = Math.max(value ?? 0, baseValue ?? 0) || 1
  const rows = [
    ...(base ? [{ key: base.key, value: baseValue, className: 'bar-base' }] : []),
    { key: result.key, value, className: `bar-current ${tone(delta, true)}` },
  ]

  return (
    <div className="glass dock-card" title={hint}>
      <span className="dock-label">{label}</span>
      <span className="dock-value">{seconds(value)}</span>
      {delta !== null && base && (
        <span className={`delta ${tone(delta, true)}`}>{signed(delta, 'сек')} спрямо {base.key}</span>
      )}
      <div className="bars">
        {rows.map((row) => (
          <div key={row.key} className="bar-row">
            <span className="bar-key">{row.key}</span>
            <span className="bar-track">
              <span
                className={`bar ${row.className}`}
                style={{ width: `${((row.value ?? 0) / max) * 100}%` }}
              />
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function QualityCard({ result }: { result: ScenarioResult }) {
  const reasons = qualityReasons(result.metrics[ALL_GROUPS], result.teleports)
  return (
    <div className={`glass dock-card quality ${reasons.length ? 'quality-failed' : 'quality-passed'}`}>
      <span className="dock-label">Качество</span>
      {reasons.length ? (
        <>
          <strong>Не се препоръчва</strong>
          <ul>{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </>
      ) : (
        <strong>Минава проверката</strong>
      )}
    </div>
  )
}

function GroupsCard({ result, changes }: {
  result: ScenarioResult
  changes: Record<string, GroupChange> | undefined
}) {
  const groups = Object.entries(result.metrics).filter(([name]) => name !== ALL_GROUPS)
  if (!groups.length) return null
  return (
    <div className="glass dock-card groups">
      <span className="dock-label">По групи (откъде → докъде)</span>
      <ul>
        {groups.map(([name, m]) => {
          const meanChange = changeOf(changes?.[name])?.mean_time_change ?? null
          return (
            <li key={name} className="group-row">
              <span className="group-name">{name}</span>
              <span>{m.arrived} от {m.expected}</span>
              <span className={`delta ${tone(meanChange, true)}`}>
                {meanChange === null ? seconds(m.mean_time) : signed(meanChange, 'сек')}
              </span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

// The bottom dock answers "what happened" first (brief §10.3).
export default function ComparisonDock({ scenario, result, base, changes }: Props) {
  if (!result) {
    return (
      <section className="dock" aria-label={`Показатели за сценарий ${scenario}`}>
        <p className="glass dock-card dock-empty">Сценарий {scenario} още не е изчислен.</p>
      </section>
    )
  }

  const allChange = changes?.[ALL_GROUPS]
  const sameTrips = changeOf(allChange)?.same_trips_completed ?? true

  return (
    <section className="dock" aria-label={`Показатели за сценарий ${scenario}`}>
      <CompletionGauge result={result} change={allChange} baseKey={base?.key ?? 'A'} />
      <TimeCompare label="Средно време" field="mean_time" result={result} base={base} change={allChange} />
      <TimeCompare
        label="P90 време"
        hint="9 от 10 пътувания пристигат за това време или по-бързо"
        field="p90_time"
        result={result}
        base={base}
        change={allChange}
      />
      <QualityCard result={result} />
      <TripAccounting metrics={result.metrics[ALL_GROUPS]} />
      <GroupsCard result={result} changes={changes} />
      {!sameTrips && base && (
        <p className="glass dock-card dock-note">
          Завършилите пътувания не са едни и същи в {base.key} и {scenario}. Сравнявай времената внимателно.
        </p>
      )}
    </section>
  )
}
