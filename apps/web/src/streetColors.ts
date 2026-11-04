import type { StreetFeature } from './comparison'
import type { ScenarioKey } from './scenarios'

// Street colours on the map and in the legend. MapLibre paint can't read CSS
// variables, so they live here as plain values (same as index.css).
export const MAP_COLORS = {
  area: '#2ee6a6',
  building: '#0e3d33',
  volume: '#2ee6a6', // scenario A: how many cars, no change to show
  more: '#ffa940', // more cars than in A
  same: '#2b5c50',
  fewer: '#22d3ee', // fewer cars than in A
  noData: '#1e3a34',
  closure: '#ff4d5e', // red dashes on a white casing, like a road barrier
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
