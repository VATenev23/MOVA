// Starting runs and reading their results from apps/api (README "Райони,
// сценарии и пускане"). The heavy work happens on workers; the site only
// asks for a run, then polls until every job has finished.

import { csrfToken, CSRF_HEADER } from './auth'
import { checkedComparison, type ComparisonData } from './comparison'
import type { ScenarioKey } from './scenarios'

export type CatalogItem = {
  code: string // what the API takes, e.g. "C1a"
  id: string
  variant: string | null
  label: string
  kind: string
  changes_routes: boolean // false: routes are fixed before the run, the effect may be understated
  where: string | null
}

export type Catalog = {
  items: CatalogItem[]
  pairs: string[][]
  excluded_pairs: { items: string[]; reason: string }[]
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export type Experiment = {
  id: string
  kind: 'compare' | 'find_variants'
  stage?: number | null // Find variants: 1 while the candidates run, 2 while the finalists are rerun
  scenario_id: string
  scenario_name: string
  region: string
  status: JobStatus
  done: number
  total: number
  jobs: {
    key: ScenarioKey
    label: string
    status: JobStatus
    attempts: number
    error_code: string | null
    error_message: string | null
    worker?: string | null // the machine of its current or last attempt (GET /api/experiments/{id})
  }[]
  created_at: string
  finished_at: string | null
  with_buses?: boolean // lines 9 and Б12 ran with the cars; absent from an API without buses
}

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  queued: 'чака работник',
  running: 'изчислява се',
  succeeded: 'готово',
  failed: 'неуспешно',
  cancelled: 'отменено',
}

export const FINISHED: JobStatus[] = ['succeeded', 'failed', 'cancelled']

// A choice the user can make: nothing (only the closure), one item, or one agreed pair.
export type Choice = { codes: string[]; label: string; understated: boolean }

export function choicesOf(catalog: Catalog): Choice[] {
  const byCode = new Map(catalog.items.map((i) => [i.code, i]))
  const choice = (codes: string[]): Choice => ({
    codes,
    label: codes.map((c) => byCode.get(c)?.label ?? c).join(' + '),
    understated: codes.some((c) => byCode.get(c)?.changes_routes === false),
  })
  return [
    { codes: [], label: 'Само затварянето', understated: false },
    ...catalog.items.map((i) => choice([i.code])),
    ...catalog.pairs.map(choice),
  ]
}

export class RunError extends Error {}

const SERVER_DOWN = 'Сървърът не отговаря. Пуснат ли е API-то (docker compose up -d)?'

export async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      credentials: 'same-origin',
      ...init,
      // Anything that changes data must echo the CSRF token (auth.ts).
      headers: init.method && init.method !== 'GET'
        ? { 'Content-Type': 'application/json', [CSRF_HEADER]: csrfToken() }
        : undefined,
    })
  } catch {
    throw new RunError(SERVER_DOWN)
  }
  if (response.status === 401) throw new RunError('Сесията изтече. Влез отново.')
  if (!response.ok) throw new RunError(await reason(response))
  if (response.status === 204) return null as T
  return (await response.json()) as T
}

// The API explains refusals in Bulgarian; show that instead of a status code.
async function reason(response: Response): Promise<string> {
  try {
    const { detail } = (await response.json()) as { detail?: unknown }
    if (typeof detail === 'string') return detail
    if (detail && typeof detail === 'object' && 'message' in detail) {
      const { message, problems } = detail as { message: string; problems?: string[] }
      return problems?.length ? `${message}: ${problems.join('; ')}` : message
    }
  } catch {
    // not JSON: fall through
  }
  return response.status >= 500 ? SERVER_DOWN : `Заявката не мина (${response.status}).`
}

export const fetchCatalog = (region: string) =>
  call<Catalog>(`/api/regions/${encodeURIComponent(region)}/interventions`)

export const listExperiments = () => call<Experiment[]>('/api/experiments')

export const fetchExperiment = (id: string) => call<Experiment>(`/api/experiments/${id}`)

// Stop a run or a search: queued jobs won't start, running ones stop SUMO at their next heartbeat.
export const cancelRun = (id: string) => call<Experiment>(`/api/experiments/${id}/cancel`, { method: 'POST' })

// --- workers (GET /api/workers): who is online and what each one runs ---

export type WorkerInfo = {
  name: string
  online: boolean
  last_seen_s: number | null
  engine_version: string | null
  jobs_last_hour: number
  current: { scenario_key: string; label: string; running_s: number; experiment_id: string | null } | null
}

export const listWorkers = () => call<WorkerInfo[]>('/api/workers')

// GET /api/regions. has_transit: the region has bus lines (docs/plans/buses.md §4.4);
// missing from an API without buses, which means no.
export type RegionInfo = { slug: string; name: string; has_transit?: boolean }

export const listRegions = () => call<RegionInfo[]>('/api/regions')

// withBuses adds lines 9 and Б12 to A, B and C. Without it the request is exactly
// what it was before buses, so a run without buses stays the same run.
export async function startRun(region: string, codes: string[], withBuses = false): Promise<Experiment> {
  const scenario = await call<{ id: string }>('/api/scenarios', {
    method: 'POST',
    body: JSON.stringify({ region, interventions: codes }),
  })
  return call<Experiment>('/api/experiments', {
    method: 'POST',
    body: JSON.stringify(withBuses ? { scenario_id: scenario.id, with_buses: true } : { scenario_id: scenario.id }),
  })
}

export async function fetchComparison(id: string): Promise<ComparisonData> {
  return checkedComparison(await call<unknown>(`/api/experiments/${id}/comparison`))
}

// --- read-only share links (brief §10.5) ---

export type ShareLink = { token: string; path: string; expires_at: string }

export type SharedExperiment = {
  scenario_name: string
  region: string
  interventions: string[]
  finished_at: string | null
  expires_at: string
}

export const shareRun = (id: string) => call<ShareLink>(`/api/experiments/${id}/share`, { method: 'POST' })

// Every link to this run stops working at once.
export const revokeShares = (id: string) =>
  call<null>(`/api/experiments/${id}/share`, { method: 'DELETE' })

// No login needed: the token in the address is the permission.
export async function fetchShared(token: string): Promise<{ experiment: SharedExperiment; data: ComparisonData }> {
  const { experiment, comparison } = await call<{ experiment: SharedExperiment; comparison: unknown }>(
    `/api/shared/${encodeURIComponent(token)}`,
  )
  return { experiment, data: checkedComparison(comparison) }
}
