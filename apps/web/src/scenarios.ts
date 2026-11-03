// The three scenarios every comparison shows (brief §7). A and B always use the
// same trips; C is a variant found by "Find variants".
export type ScenarioKey = 'A' | 'B' | 'C'

export const SCENARIOS: { key: ScenarioKey; label: string }[] = [
  { key: 'A', label: 'Преди' },
  { key: 'B', label: 'Затворено' },
  { key: 'C', label: 'Вариант' },
]

// Headline numbers for one scenario. null means "not computed / no arrivals",
// never zero (AGENTS.md: null ≠ 0).
export type HeadlineMetrics = {
  completionRate: number | null // 0..1
  meanTimeS: number | null
  p90TimeS: number | null
}
