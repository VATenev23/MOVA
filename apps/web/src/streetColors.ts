import type { StreetFeature } from './comparison'
import type { ScenarioKey } from './scenarios'

// Street colours on the map and in the legend. MapLibre paint can't read CSS
// variables, so they live here as plain values (same as index.css).
export const MAP_COLORS = {
  area: '#eef4ff',
  building: '#2b3e5e',
  volume: '#dfe6f2', // scenario A: how many cars, no change to show
  more: '#ffa940', // more cars than in A
  same: '#4a5262',
  fewer: '#22d3ee', // fewer cars than in A
  noData: '#4d6286', // streets with no car, lighter than the land so they stay visible
  closure: '#ff4d5e', // red dashes on a white casing, like a road barrier
}

// Bus lines: one colour each, away from the street colours (orange, cyan, red).
// Missed stops use the warning orange of the quality check.
const BUS_LINE_PALETTE = ['#a78bfa', '#a3e635', '#f472b6', '#fde047']
export const BUS_COLORS = { stop: '#eef4ff', stopEdge: '#0a0e16', missed: '#ffa940' }

// The same line always gets the same colour: lines sorted by name, then the palette in order.
export function busLineColors(lines: string[]): Record<string, string> {
  const names = [...new Set(lines)].sort((a, b) => a.localeCompare(b, 'bg', { numeric: true }))
  return Object.fromEntries(names.map((name, i) => [name, BUS_LINE_PALETTE[i % BUS_LINE_PALETTE.length]]))
}

// "Night blue" over the OpenFreeMap dark style: its near-black hid the
// streets and blocks, so land, roads and labels get lighter blues.
export const BASEMAP_COLORS = {
  land: '#17233a',
  residential: '#1a2740',
  park: '#1b2c3c',
  water: '#0f1a2c',
  building: '#22324d', // flat footprints, under the 3D buildings
  road: '#3d5376',
  majorRoad: '#50689a',
  roadCasing: '#2c3d58',
  label: '#9fb1cf',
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
