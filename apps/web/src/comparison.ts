import type { ScenarioKey } from './scenarios'

// Comparison data as the simulation writes it (packages/simulation, Stage 0).
// Field names stay snake_case like the Python output. This is a web-side draft
// until the comparison contract (issue #6) is agreed in packages/contracts.

export type DataLevel = 'synthetic fixture' | 'working model' | 'validated'

export const DATA_LEVEL_LABELS: Record<DataLevel, string> = {
  'synthetic fixture': 'Синтетичен пример',
  'working model': 'Работен модел',
  validated: 'Проверено с преброяване',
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
  mean_time: number | null
  p90_time: number | null
  total_time: number
  total_time_is_lower_bound: boolean
}

export type ScenarioResult = {
  key: ScenarioKey
  label: string
  closed_edges: string[]
  quality: { passed: boolean; reasons: string[] }
  teleports: number
  metrics: Record<string, GroupMetrics>
}

export type GroupChange =
  | {
      completion_rate_change: number
      mean_time_change: number | null
      mean_time_change_pct: number | null
      p90_time_change: number | null
      same_trips_completed: boolean
    }
  | { note: string }

export type Comparison = {
  base: ScenarioKey
  variant: ScenarioKey
  groups: Record<string, GroupChange>
}

export type ComparisonData = {
  draft: string
  data_level: DataLevel
  network: string
  source: {
    run_id: string
    created_at: string
    engine_version: string
    application_revision: string | null
  }
  scenarios: ScenarioResult[]
  comparisons: Comparison[]
}

export async function loadComparison(url: string): Promise<ComparisonData> {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`Файлът с резултати не се зареди (${response.status}).`)
  }
  let data: ComparisonData
  try {
    data = (await response.json()) as ComparisonData
  } catch {
    // The dev server answers a missing file with index.html, which isn't JSON.
    throw new Error('Файлът с резултати липсва или не е JSON.')
  }
  if (!Array.isArray(data.scenarios) || !Array.isArray(data.comparisons)) {
    throw new Error('Файлът с резултати няма очаквания формат.')
  }
  // Refuse to show numbers whose trip counts don't add up (brief §8).
  for (const scenario of data.scenarios) {
    for (const [group, m] of Object.entries(scenario.metrics)) {
      const counted = m.arrived + m.running + m.not_departed + m.unroutable + m.missing
      if (counted !== m.expected) {
        throw new Error(
          `Сценарий ${scenario.key}, група ${group}: отчетени ${counted} от ${m.expected} пътувания.`,
        )
      }
    }
  }
  return data
}

// Why a scenario must not be recommended, in Bulgarian, built from the counts
// rather than from the simulation's English reason strings.
export function qualityReasons(m: GroupMetrics, teleports: number): string[] {
  const reasons = []
  if (m.unroutable) reasons.push(`${m.unroutable} пътувания нямат маршрут`)
  if (m.missing) reasons.push(`${m.missing} пътувания нямат запис от SUMO`)
  const unfinished = m.running + m.not_departed
  if (unfinished) reasons.push(`${unfinished} пътувания не завършиха в симулираното време`)
  if (teleports) reasons.push(`${teleports} телепортирания в SUMO`)
  return reasons
}
