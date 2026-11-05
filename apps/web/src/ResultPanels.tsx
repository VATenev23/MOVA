import {
  ALL_GROUPS,
  changeOf,
  qualityReasons,
  type GroupChange,
  type ScenarioResult,
} from './comparison'
import Panel from './Panel'

// The numbers that answer "what happened" first (brief §10.3), one panel each.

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

// Group names come from the simulation ("inside->Георги Попаянов N"); only
// their wording changes for the screen.
function groupLabel(name: string): string {
  return name
    .replace('->', ' → ')
    .replace(/\binside\b/, 'вътре в района')
    .replace(/\bunnamed\b/g, 'улица без име')
}

// Ring showing the share of expected trips that arrived.
export function CompletionPanel({ result, change, baseKey }: {
  result: ScenarioResult
  change: GroupChange | undefined
  baseKey: string
}) {
  const m = result.groups[ALL_GROUPS]
  const share = m.expected ? m.arrived / m.expected : 0
  const radius = 36
  const circumference = 2 * Math.PI * radius
  const delta = changeOf(change)?.completion_rate_change ?? null
  const points = delta === null ? null : delta * 100

  return (
    <Panel title="Завършени пътувания" className="completion">
      <svg className="gauge" viewBox="0 0 92 92" aria-hidden="true">
        <circle className="gauge-ticks" cx="46" cy="46" r="44" />
        <circle className="gauge-track" cx="46" cy="46" r={radius} />
        <circle
          className={`gauge-value ${share < 1 ? 'worse' : 'better'}`}
          cx="46"
          cy="46"
          r={radius}
          strokeDasharray={`${share * circumference} ${circumference}`}
          transform="rotate(-90 46 46)"
        />
        <text x="46" y="51" textAnchor="middle">{Math.round(share * 100)}%</text>
      </svg>
      <div>
        <span className="big-number">{m.arrived}</span>
        <span className="unit">от {m.expected}</span>
        {points !== null && (
          <span className={`delta ${tone(points, false)}`}>{signed(points, 'п.п.')} спрямо {baseKey}</span>
        )}
      </div>
    </Panel>
  )
}

// One time metric as bars: the base scenario and the selected one.
export function TimePanel({ title, hint, field, result, base, change }: {
  title: string
  hint?: string
  field: 'mean_time_s' | 'p90_time_s'
  result: ScenarioResult
  base: ScenarioResult | undefined
  change: GroupChange | undefined
}) {
  const value = result.groups[ALL_GROUPS][field]
  const baseValue = base?.groups[ALL_GROUPS][field] ?? null
  const delta = changeOf(change)?.[field === 'mean_time_s' ? 'mean_time_change_s' : 'p90_time_change_s'] ?? null
  const max = Math.max(value ?? 0, baseValue ?? 0) || 1
  const rows = [
    ...(base ? [{ key: base.key, value: baseValue, className: 'bar-base' }] : []),
    { key: result.key, value, className: `bar-current ${tone(delta, true)}` },
  ]

  return (
    <Panel
      title={title}
      aside={delta !== null && base ? <span className={`delta ${tone(delta, true)}`}>{signed(delta, 'сек')}</span> : undefined}
    >
      <div title={hint}>
        <span className="big-number">{value === null ? '—' : Math.round(value)}</span>
        <span className="unit">сек</span>
      </div>
      <div className="bars">
        {rows.map((row) => (
          <div key={row.key} className="bar-row">
            <span className="bar-key">{row.key}</span>
            <span className="bar-track">
              <span className={`bar ${row.className}`} style={{ width: `${((row.value ?? 0) / max) * 100}%` }} />
            </span>
            <span className="bar-value">{seconds(row.value)}</span>
          </div>
        ))}
      </div>
    </Panel>
  )
}

export function QualityPanel({ result }: { result: ScenarioResult }) {
  const reasons = qualityReasons(result)
  return (
    <Panel title="Проверка за качество" className={reasons.length ? 'quality-failed' : 'quality-passed'}>
      {reasons.length ? (
        <>
          <strong className="quality-verdict">Не се препоръчва</strong>
          <ul className="quality-reasons">{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
        </>
      ) : (
        <strong className="quality-verdict">Минава проверката</strong>
      )}
    </Panel>
  )
}

// Ranking of origin -> destination groups by how much their mean time changed
// against the base scenario; for A itself, by mean time.
export function GroupsPanel({ result, changes, baseKey = 'A' }: {
  result: ScenarioResult
  changes: Record<string, GroupChange> | undefined
  baseKey?: string
}) {
  const rows = Object.entries(result.groups)
    .filter(([name]) => name !== ALL_GROUPS)
    .map(([name, m]) => {
      const change = changes ? changeOf(changes[name])?.mean_time_change_s ?? null : null
      return { name, trips: m.expected, value: changes ? change : m.mean_time_s }
    })
    .sort((a, b) => Math.abs(b.value ?? 0) - Math.abs(a.value ?? 0))
  if (!rows.length) return null
  const max = Math.max(...rows.map((r) => Math.abs(r.value ?? 0))) || 1

  return (
    <Panel
      title={changes ? 'Кой губи и кой печели' : 'Средно време по групи'}
      aside={changes ? `средно време спрямо ${baseKey}` : 'откъде → докъде'}
      className="groups"
    >
      <ol className="ranking">
        {rows.map((row) => (
          <li key={row.name} className="ranking-row">
            <span className="ranking-name" title={row.name}>
              {groupLabel(row.name)} <small>{row.trips} пътувания</small>
            </span>
            <span className="bar-track">
              <span
                className={`bar ${changes ? `bar-current ${tone(row.value, true)}` : 'bar-current'}`}
                style={{ width: `${(Math.abs(row.value ?? 0) / max) * 100}%` }}
              />
            </span>
            <span className={`bar-value ${changes ? tone(row.value, true) : ''}`}>
              {row.value === null ? '—' : changes ? signed(row.value, 'сек') : seconds(row.value)}
            </span>
          </li>
        ))}
      </ol>
    </Panel>
  )
}
