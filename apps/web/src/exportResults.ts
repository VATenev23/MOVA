// JSON and CSV export of the comparison on screen (brief §10.5: P0 has JSON/CSV
// export and a print style; no PDF generator). Only numbers from the results.

import type { ComparisonData } from './comparison'

function download(name: string, type: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

function fileStem(data: ComparisonData) {
  return `mova-${data.experiment_id ?? 'primer'}`
}

export function downloadJson(data: ComparisonData) {
  download(`${fileStem(data)}.json`, 'application/json', JSON.stringify(data, null, 2))
}

const COLUMNS = [
  'scenario', 'group', 'expected', 'arrived', 'running', 'not_departed', 'unroutable', 'missing',
  'completion_rate', 'mean_time_s', 'p90_time_s', 'total_time_s', 'total_time_is_lower_bound',
] as const

// One row per scenario and trip group. An empty cell is null (no arrivals), never 0.
export function comparisonCsv(data: ComparisonData): string {
  const cell = (value: unknown) => {
    if (value === null || value === undefined) return ''
    const text = String(value)
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  const rows = data.scenarios.flatMap((s) =>
    Object.entries(s.groups).map(([group, m]) =>
      [s.key, group, ...COLUMNS.slice(2).map((c) => m[c as keyof typeof m])].map(cell).join(','),
    ),
  )
  return [COLUMNS.join(','), ...rows].join('\n') + '\n'
}

export function downloadCsv(data: ComparisonData) {
  // The BOM makes Excel read the Cyrillic group names as UTF-8.
  download(`${fileStem(data)}.csv`, 'text/csv;charset=utf-8', '﻿' + comparisonCsv(data))
}
