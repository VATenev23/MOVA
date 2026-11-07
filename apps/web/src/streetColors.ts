import type { StreetFeature } from './comparison'
import type { ScenarioKey } from './scenarios'

// Street colours on the map and in the legend. MapLibre paint can't read CSS
// variables, so they live here as plain values.
export const MAP_COLORS = {
  area: '#5b5bd6',
  building: '#d3d9e4',
  volume: '#5b5bd6', // scenario A: how many cars, no change to show
  more: '#c0673f', // more cars than in A
  same: '#9aa9b8',
  fewer: '#1b9a90', // fewer cars than in A
  noData: '#b7bfca',
  closure: '#1e2140',
}

// Largest change in cars on any street, so the colour scale fits the data.
export function maxChange(streets: StreetFeature[], scenario: ScenarioKey): number {
  let max = 0
  for (const f of streets) {
    const a = f.properties.scenarios.A
    const s = f.properties.scenarios[scenario]
    if (a && s) max = Math.max(max, Math.abs(s.vehicles - a.vehicles))
  }
  return max
}
