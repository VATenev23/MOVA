import type { ScenarioKey } from './scenarios'

// Comparison data in the agreed contract: packages/contracts/comparison.schema.json
// (schema_version 1). Times in seconds, lengths in metres, coordinates WGS84.

export type DataLevel = 'synthetic_fixture' | 'working_model' | 'validated'

export const DATA_LEVEL_LABELS: Record<DataLevel, string> = {
  synthetic_fixture: 'Синтетичен пример',
  working_model: 'Работен модел',
  validated: 'Проверено с преброяване',
}

// What each data level means, in one sentence for the notice on the map.
export const DATA_LEVEL_NOTES: Record<DataLevel, string> = {
  synthetic_fixture: 'Числата са от изкуствена тестова мрежа, не от истински град.',
  working_model: 'Истинска карта от OpenStreetMap, но трафикът е допуснат, не е измерен.',
  validated: 'Моделът е сверен с преброяване на място.',
}

export const ALL_GROUPS = 'all'

// null means "no arrivals", never zero (AGENTS.md: null ≠ 0).
export type GroupMetrics = {
  expected: number
  arrived: number
  running: number
  not_departed: number
  unroutable: number
  missing: number
  completion_rate: number
  mean_time_s: number | null
  p90_time_s: number | null
  total_time_s: number
  total_time_is_lower_bound: boolean
}

export type QualityCode =
  | 'unroutable' | 'missing_record' | 'unfinished' | 'teleports' | 'unexpected_record'
  | 'bus_missed_stop' | 'bus_incomplete' // only in runs with buses

export type AppliedIntervention = {
  id: string
  variant: string | null
  label: string
  changes_routes: boolean
}

// Public transport. Where the bus times come from: the published timetable or a GTFS feed.
export type TransitSource = {
  kind: 'timetable' | 'gtfs'
  label: string
  attribution: string
  clock_at_model_zero: string // wall-clock time at model time 0, "HH:MM"
  dwell_s: number
}

// Same accounting as trips: every expected bus ends in exactly one of these.
export type TransitBuses = {
  expected: number
  arrived: number
  running: number
  not_departed: number
  unroutable: number
  missing: number
}

export type TransitStop = { id: string; name: string; served: boolean }

export type TransitLine = {
  id: string // line + direction, e.g. "9:centre"; the same in A/B/C
  line: string
  direction: string
  buses: TransitBuses
  // null means no bus arrived, never zero (null ≠ 0).
  mean_time_s: number | null
  p90_time_s: number | null
  stops: TransitStop[]
  missed_stops: number
  detour_m: number
  geometry: { type: 'LineString'; coordinates: [number, number][] }
}

export type TransitStopFeature = {
  type: 'Feature'
  geometry: { type: 'Point'; coordinates: [number, number] }
  properties: { id: string; name: string; lines: string[] } // line ids that stop here, e.g. "9:centre"
}

export type TransitBlock = {
  source: TransitSource
  lines: TransitLine[]
  stops_geojson: { type: 'FeatureCollection'; features: TransitStopFeature[] }
}

// Change of one line between two scenarios. Time changes are null when no bus arrived in one
// of them (null ≠ 0).
export type TransitChange = {
  mean_time_change_s: number | null
  p90_time_change_s: number | null
  missed_stops_change: number
  detour_change_m: number
  same_buses_completed: boolean
}

export type ScenarioResult = {
  key: ScenarioKey
  label: string
  closed_edges: string[]
  interventions?: AppliedIntervention[] // only C: what was added on top of the closure
  quality: { passed: boolean; teleports: number; reasons: { code: QualityCode; count: number }[] }
  groups: Record<string, GroupMetrics>
  // SUMO's estimate (HBEFA), not a measurement. is_lower_bound: some trips didn't finish, so it's partly counted.
  emissions?: { co2_kg: number; fuel_l: number; vehicle_km: number; emission_class: string; is_lower_bound: boolean }
  // Expected trips by when they wanted to leave, in 10-minute steps. mean_time_s null: none arrived (null ≠ 0).
  time_profile?: TimeStep[]
  // Absent (never null) in runs without buses.
  transit?: TransitBlock
}

export type TimeStep = { begin_s: number; end_s: number; departing: number; arrived: number; mean_time_s: number | null }

export type GroupChange =
  | {
      completion_rate_change: number
      mean_time_change_s: number | null
      mean_time_change_pct: number | null
      p90_time_change_s: number | null
      same_trips_completed: boolean
    }
  | { only_in: ScenarioKey }

export type Comparison = {
  base: ScenarioKey
  variant: ScenarioKey
  groups: Record<string, GroupChange>
  // Keyed by line id. Absent (never null) unless both scenarios have buses.
  transit?: Record<string, TransitChange>
}

export type StreetScenario = { vehicles: number; mean_travel_time_s: number | null; co2_kg?: number }

export type StreetFeature = {
  type: 'Feature'
  geometry: { type: 'LineString'; coordinates: [number, number][] }
  properties: {
    edge_id: string
    name: string | null
    length_m: number
    closed_in: ScenarioKey[]
    scenarios: Partial<Record<ScenarioKey, StreetScenario>>
  }
}

export type ComparisonData = {
  schema_version: 1
  experiment_id: string | null
  region: { id: string; name: string }
  data_level: DataLevel
  source: {
    run_id?: string | null
    engine_version: string
    application_revision: string | null
    created_at: string
  }
  simulation_window: { begin_s: number; end_s: number }
  scenarios: ScenarioResult[]
  comparisons: Comparison[]
  streets?: { type: 'FeatureCollection'; features: StreetFeature[] }
}

const QUALITY_LABELS: Record<QualityCode, (n: number) => string> = {
  unroutable: (n) => `${n} пътувания нямат маршрут`,
  missing_record: (n) => `${n} пътувания нямат запис от SUMO`,
  unfinished: (n) => `${n} пътувания не завършиха в симулираното време`,
  teleports: (n) => `${n} телепортирания в SUMO`,
  unexpected_record: (n) => `${n} записа не отговарят на очаквано пътуване`,
  bus_missed_stop: (n) => (n === 1 ? '1 пропусната автобусна спирка' : `${n} пропуснати автобусни спирки`),
  bus_incomplete: (n) => (n === 1 ? '1 автобус не стигна до края' : `${n} автобуса не стигнаха до края`),
}

// The change in a group, or undefined when the group exists in only one scenario.
export function changeOf(change: GroupChange | undefined) {
  return change && !('only_in' in change) ? change : undefined
}

// Why a scenario must not be recommended, in Bulgarian.
export function qualityReasons(scenario: ScenarioResult): string[] {
  return scenario.quality.reasons.map((r) => QUALITY_LABELS[r.code](r.count))
}

// Rules from packages/contracts/README.md that the schema can't check.
// Numbers that break them are refused, not shown (brief §8).
function checkRules(data: ComparisonData) {
  if (data.schema_version !== 1) {
    throw new Error(`Непознат формат на резултатите (schema_version ${data.schema_version}).`)
  }
  const expected = new Set<number>()
  for (const scenario of data.scenarios) {
    for (const [group, m] of Object.entries(scenario.groups)) {
      const counted = m.arrived + m.running + m.not_departed + m.unroutable + m.missing
      if (counted !== m.expected) {
        throw new Error(
          `Сценарий ${scenario.key}, група ${group}: отчетени ${counted} от ${m.expected} пътувания.`,
        )
      }
    }
    if (scenario.quality.passed !== (scenario.quality.reasons.length === 0)) {
      throw new Error(`Сценарий ${scenario.key}: проверката за качество си противоречи.`)
    }
    const profile = scenario.time_profile
    if (profile?.length) {
      // Same rule as the API (comparison.rule_problems): the steps add up to the whole hour.
      const all = scenario.groups[ALL_GROUPS]
      if (profile.reduce((n, s) => n + s.departing, 0) !== all.expected ||
          profile.reduce((n, s) => n + s.arrived, 0) !== all.arrived) {
        throw new Error(`Сценарий ${scenario.key}: 10-минутните интервали не се събират до всички пътувания.`)
      }
    }
    expected.add(scenario.groups[ALL_GROUPS].expected)
  }
  if (expected.size > 1) {
    throw new Error('Сценариите нямат еднакъв брой пътувания, затова не са сравними.')
  }
  checkTransit(data.scenarios)
}

// The bus rules from docs/plans/buses.md §3: every bus counted once, the same
// lines with the same buses in A, B and C, and buses in all scenarios or none.
function checkTransit(scenarios: ScenarioResult[]) {
  const withBuses = scenarios.filter((s) => s.transit)
  if (!withBuses.length) return
  if (withBuses.length !== scenarios.length) {
    throw new Error('Автобусите са само в част от сценариите, затова не са сравними.')
  }
  const lineKey = (s: ScenarioResult) =>
    s.transit!.lines.map((l) => `${l.id}=${l.buses.expected}`).sort().join(',')
  for (const scenario of withBuses) {
    for (const line of scenario.transit!.lines) {
      const b = line.buses
      if (b.arrived + b.running + b.not_departed + b.unroutable + b.missing !== b.expected) {
        throw new Error(`Сценарий ${scenario.key}, линия ${line.line} ${line.direction}: автобусите не се събират.`)
      }
      if (line.missed_stops !== line.stops.filter((s) => !s.served).length) {
        throw new Error(`Сценарий ${scenario.key}, линия ${line.line} ${line.direction}: пропуснатите спирки не се събират.`)
      }
    }
    if (lineKey(scenario) !== lineKey(withBuses[0])) {
      throw new Error('Сценариите нямат едни и същи автобусни линии, затова не са сравними.')
    }
  }
}

export async function loadComparison(url: string): Promise<ComparisonData> {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`Файлът с резултати не се зареди (${response.status}).`)
  }
  let data: unknown
  try {
    data = await response.json()
  } catch {
    // The dev server answers a missing file with index.html, which isn't JSON.
    throw new Error('Файлът с резултати липсва или не е JSON.')
  }
  return checkedComparison(data)
}

// The same checks for a comparison from the API as for one from a file.
export function checkedComparison(raw: unknown): ComparisonData {
  const data = raw as ComparisonData
  if (!data || !Array.isArray(data.scenarios) || !Array.isArray(data.comparisons)) {
    throw new Error('Резултатите нямат очаквания формат.')
  }
  checkRules(data)
  return data
}
