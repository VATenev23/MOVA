// „Намери варианти“ (brief §9): start a search, read its result in the shape of
// packages/contracts/variants.schema.json, and turn its codes into Bulgarian.
// Every sentence here is built from numbers in the result, never invented.

import { checkedComparison, type ComparisonData } from './comparison'
import { call, type Catalog, type Experiment } from './runs'

export const LEVELS = [0.8, 1.0, 1.2]
const STAGE2_SEEDS = 2
const MAX_FINALISTS = 3

export type VariantItem = { code: string; id: string; variant: string | null; label: string; changes_routes: boolean }

export type Verdict = {
  name: string
  changes: number
  valid: boolean
  why_invalid: string[]
  out_of_range: string[]
  compared_runs: number
  faster_in_runs: number
  mean_change_s: number | null
  worst_group_change_s: number | null
  worst_group: string | null
  dominated_by: string | null
}

export type Finalist = Verdict & { labels: string[]; confirmed: boolean; rerun_failures: string[] }

export type RunReason =
  | 'unroutable' | 'missing_record' | 'unfinished' | 'teleports' | 'unexpected_record'
  | 'bus_missed_stop' | 'bus_incomplete'
  | 'cuts_access' | 'invalid_scenario' | 'run_failed'

export type VariantRun = {
  candidate: string
  level: number
  seed: number
  passed: boolean
  reasons: RunReason[]
  mean_time_s: number | null
}

export type VariantsData = {
  schema_version: 1
  experiment_id: string | null
  data_level: ComparisonData['data_level']
  traffic_levels: { level: number; trips: number }[]
  candidates: { name: string; interventions: VariantItem[] }[]
  rejected_before_running: { name: string; reason: string }[]
  runs: VariantRun[]
  stage1: Verdict[]
  finalists: Finalist[]
  limits: string[]
  wall_time_s: number
}

// How many simulations a search will run, before it starts (shown on the form).
export function plannedRuns(catalog: Catalog) {
  const candidates = catalog.items.length + catalog.pairs.length
  return {
    candidates,
    stage1: LEVELS.length * (candidates + 2), // A, B and every candidate at each level
    stage2Max: LEVELS.length * STAGE2_SEEDS * (1 + MAX_FINALISTS), // B and up to three finalists
  }
}

export async function startSearch(region: string): Promise<Experiment> {
  // A search starts from the closure alone: the candidates come from the catalog.
  const scenario = await call<{ id: string }>('/api/scenarios', {
    method: 'POST',
    body: JSON.stringify({ region, interventions: [] }),
  })
  return call<Experiment>('/api/experiments', {
    method: 'POST',
    body: JSON.stringify({ scenario_id: scenario.id, kind: 'find_variants' }),
  })
}

export const fetchVariants = (id: string) => call<VariantsData>(`/api/experiments/${id}/variants`)

export async function fetchFinalistComparison(id: string, name: string): Promise<ComparisonData> {
  return checkedComparison(await call<unknown>(`/api/experiments/${id}/variants/${encodeURIComponent(name)}/comparison`))
}

// --- Bulgarian wording, from the result's own codes and numbers ---

const REASONS: Record<RunReason, string> = {
  unroutable: 'има пътувания без маршрут',
  missing_record: 'липсват записи за пътувания',
  unfinished: 'има незавършени пътувания',
  teleports: 'има телепортирания в SUMO',
  unexpected_record: 'има неочаквани записи',
  bus_missed_stop: 'кара автобус да пропусне спирка',
  bus_incomplete: 'има автобус, който не стигна до края',
  cuts_access: 'откъсва част от квартала: някои пътувания остават без път',
  invalid_scenario: 'намесата не може да се приложи към мрежата',
  run_failed: 'пускането се провали',
}

export const level = (value: number) => value.toLocaleString('bg-BG', { minimumFractionDigits: 1 })

export const seconds = (value: number) =>
  `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toLocaleString('bg-BG', { maximumFractionDigits: 1 })} сек`

// Why a candidate is never recommended: its own failed runs, where B passed.
export function whyNever(data: VariantsData, name: string): string[] {
  const basePassed = new Set(data.runs.filter((r) => r.candidate === 'B' && r.passed).map((r) => `${r.level}:${r.seed}`))
  const lines = data.runs
    .filter((r) => r.candidate === name && !r.passed && basePassed.has(`${r.level}:${r.seed}`))
    .map((r) => `при трафик ${level(r.level)}: ${r.reasons.map((code) => REASONS[code] ?? code).join(', ') || 'неуспешно'}`)
  return [...new Set(lines)]
}

// Traffic levels where B itself fails: outside the model's working range, they judge no one.
export function outOfRangeLevels(data: VariantsData): number[] {
  const levels = data.runs.filter((r) => r.candidate === 'B' && !r.passed).map((r) => r.level)
  return [...new Set(levels)].sort()
}

export function itemsOf(data: VariantsData, name: string): VariantItem[] {
  return data.candidates.find((c) => c.name === name)?.interventions ?? []
}
