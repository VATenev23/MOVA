// The three scenarios every comparison shows (brief §7). A and B always use the
// same trips; C is a variant found by "Find variants".
export type ScenarioKey = 'A' | 'B' | 'C'

export const SCENARIOS: { key: ScenarioKey; label: string }[] = [
  { key: 'A', label: 'Преди' },
  { key: 'B', label: 'Затворено' },
  { key: 'C', label: 'Вариант' },
]
