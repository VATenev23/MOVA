import type { ScenarioResult, TransitChange, TransitLine } from './comparison'
import Panel from './Panel'
import { seconds, signed, tone } from './format'
import { busLineColors } from './streetColors'

type Props = {
  result: ScenarioResult
  base: ScenarioResult | undefined
  changes: Record<string, TransitChange> | undefined // comparisons[i].transit, by line id
}

const metres = (value: number) => `${Math.round(value).toLocaleString('bg-BG')} м`

// Buses that didn't arrive, in the same words as the trip accounting.
const NOT_ARRIVED = [
  { field: 'running', label: 'още в движение' },
  { field: 'not_departed', label: 'не тръгнали' },
  { field: 'unroutable', label: 'без маршрут' },
  { field: 'missing', label: 'без запис' },
] as const

// „Градски транспорт“ (docs/plans/buses.md §5): per line and direction, how many
// buses got through, how long they took against the base, and which stops they
// served. Only numbers from the result; null is „—“, never 0.
export default function TransitPanel({ result, base, changes }: Props) {
  const transit = result.transit
  if (!transit) return null
  const colors = busLineColors(transit.lines.map((l) => l.line))
  const lines = [...transit.lines].sort(
    (a, b) => Object.keys(colors).indexOf(a.line) - Object.keys(colors).indexOf(b.line),
  )
  const baseLines = new Map(base?.transit?.lines.map((l) => [l.id, l]))
  const { source } = transit

  return (
    <Panel
      title="Градски транспорт"
      aside={changes && base ? `средно време спрямо ${base.key}` : 'по линии и посоки'}
      className="transit"
    >
      <ul className="transit-lines">
        {lines.map((line) => (
          <LineRow
            key={line.id}
            line={line}
            color={colors[line.line]}
            base={changes ? baseLines.get(line.id) : undefined}
            baseKey={base?.key}
            change={changes?.[line.id]}
            showDetour={result.key !== 'A'}
          />
        ))}
      </ul>
      <p className="transit-source">
        {source.label}. {source.attribution}.
      </p>
      <p className="transit-source">
        Допускания: спирка {source.dwell_s} сек; {source.clock_at_model_zero} = начало на модела. Разписанието е план, не
        наблюдавани автобуси. Пътниците не са моделирани.
      </p>
    </Panel>
  )
}

type LineRowProps = {
  line: TransitLine
  color: string
  base: TransitLine | undefined
  baseKey: string | undefined
  change: TransitChange | undefined
  showDetour: boolean
}

function LineRow({ line, color, base, baseKey, change, showDetour }: LineRowProps) {
  const { buses } = line
  const delta = change?.mean_time_change_s ?? null
  const missed = line.stops.filter((s) => !s.served)
  const notArrived = NOT_ARRIVED.filter((s) => buses[s.field] > 0)

  return (
    <li className="transit-line">
      <div className="transit-line-head">
        <span className="transit-badge" style={{ borderColor: color, color }}>{line.line}</span>
        <span className="transit-direction">{line.direction}</span>
        {change && (
          <span className={`delta ${tone(delta, true)}`}>
            {delta === null ? '—' : signed(delta, 'сек')}
          </span>
        )}
      </div>
      <dl className="transit-facts">
        <dt>Автобуси</dt>
        <dd className={buses.arrived < buses.expected ? 'worse' : ''}>
          {buses.arrived} от {buses.expected} пристигнаха
          {notArrived.map((s) => `, ${buses[s.field]} ${s.label}`).join('')}
        </dd>
        <dt>Средно време</dt>
        <dd>
          {seconds(line.mean_time_s)}
          {base && <span className="transit-base"> ({baseKey}: {seconds(base.mean_time_s)})</span>}
        </dd>
        <dt>Спирки</dt>
        <dd className={missed.length ? 'transit-missed' : ''}>
          {missed.length
            ? `пропуска ${missed.length} от ${line.stops.length}: ${missed.map((s) => s.name).join(', ')}`
            : `всички ${line.stops.length} обслужени`}
        </dd>
        {showDetour && (
          <>
            {/* detour_m is measured against the line in A, also when C is compared with B */}
            <dt>Заобикаляне спрямо A</dt>
            <dd>{line.detour_m > 0 ? metres(line.detour_m) : 'няма'}</dd>
          </>
        )}
      </dl>
      {change && !change.same_buses_completed && (
        <p className="run-note">Пристигналите автобуси не са едни и същи в {baseKey} и тук. Сравнявай времената внимателно.</p>
      )}
    </li>
  )
}

// The warning for missed stops (plan §5), next to the quality check: a variant
// that makes a bus skip a stop is never recommended (decision 0003 style).
export function MissedStopsWarning({ result }: { result: ScenarioResult }) {
  const missed = (result.transit?.lines ?? [])
    .map((line) => ({ line, stops: line.stops.filter((s) => !s.served) }))
    .filter((m) => m.stops.length)
  if (!missed.length) return null
  // B is the closure itself; only C is a variant.
  const who = result.key === 'A' ? 'В сценарий A' : result.key === 'B' ? 'Затварянето кара' : 'Вариантът кара'
  return (
    <Panel title="Пропуснати спирки" className="notice">
      <ul className="quality-reasons">
        {missed.map(({ line, stops }) => (
          <li key={line.id}>
            {result.key === 'A'
              ? `${who} линия ${line.line} ${line.direction} пропуска `
              : `${who} линия ${line.line} ${line.direction} да пропусне `}
            {stops.length === 1 ? 'спирка' : 'спирки'} {stops.map((s) => s.name).join(', ')}.
          </li>
        ))}
      </ul>
    </Panel>
  )
}
