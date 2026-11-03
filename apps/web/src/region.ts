import type { Feature, Polygon } from 'geojson'

// Study area for decision D1. Copied from data/regions/meden-rudnik/region.json
// (PR #43) until the web app can load region data from the API.
export const MEDEN_RUDNIK = {
  name: 'ж.к. Меден рудник, Бургас',
  closedStreet: 'Петрова нива',
  studyAreaStatus: 'предварителен',
  bbox: { south: 42.4546, west: 27.4151, north: 42.4636, east: 27.4273 },
} as const

export function bboxPolygon(b: typeof MEDEN_RUDNIK.bbox): Feature<Polygon> {
  return {
    type: 'Feature',
    properties: {},
    geometry: {
      type: 'Polygon',
      coordinates: [[
        [b.west, b.south],
        [b.east, b.south],
        [b.east, b.north],
        [b.west, b.north],
        [b.west, b.south],
      ]],
    },
  }
}
