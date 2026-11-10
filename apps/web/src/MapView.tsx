import { useEffect, useRef, useState } from 'react'
import type { ExpressionSpecification, FilterSpecification, GeoJSONSource } from 'maplibre-gl'
import { MapLibreMap, Marker, NavigationControl, Popup, setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { StreetFeature } from './comparison'
import { MEDEN_RUDNIK, bboxPolygon } from './region'
import type { ScenarioKey } from './scenarios'
import { BASEMAP_COLORS, MAP_COLORS, maxChange } from './streetColors'

// MapLibre finds its worker file next to its own script, but Vite bundles that
// script elsewhere. Point it at the worker file explicitly (dev and build).
setWorkerUrl(workerUrl)

// Free OpenStreetMap-based basemap, no API key. Its style carries the OSM attribution.
const BASEMAP_STYLE = 'https://tiles.openfreemap.org/styles/dark'

// Tilted 3D view over the study area.
const CAMERA = { pitch: 55, bearing: -20 }

// MapLibre can't read nested objects or arrays from GeoJSON properties, so each
// street gets flat values per scenario: vA/vB (cars), tA/tB (seconds),
// closedB, and dB (cars in B minus cars in A).
function flatten(streets: StreetFeature[]) {
  return {
    type: 'FeatureCollection' as const,
    features: streets.map((f) => {
      const p = f.properties
      const flat: Record<string, unknown> = { edge_id: p.edge_id, name: p.name, length_m: p.length_m }
      for (const key of ['A', 'B', 'C'] as const) {
        const s = p.scenarios[key]
        if (!s) continue
        flat[`v${key}`] = s.vehicles
        flat[`t${key}`] = s.mean_travel_time_s
        flat[`closed${key}`] = p.closed_in.includes(key)
        const a = p.scenarios.A
        if (key !== 'A' && a) flat[`d${key}`] = s.vehicles - a.vehicles
      }
      return { ...f, properties: flat }
    }),
  }
}

function widthBy(scenario: ScenarioKey): ExpressionSpecification {
  // Line width grows with the number of cars, so busy streets stand out.
  return ['interpolate', ['linear'], ['coalesce', ['get', `v${scenario}`], 0], 0, 1.5, 100, 4, 500, 9]
}

function colorBy(scenario: ScenarioKey, max: number): ExpressionSpecification {
  const cars: ExpressionSpecification = ['coalesce', ['get', `v${scenario}`], 0]
  const carsInA: ExpressionSpecification = ['coalesce', ['get', 'vA'], 0]
  if (scenario === 'A' || max === 0) {
    return ['case', ['==', cars, 0], MAP_COLORS.noData, MAP_COLORS.volume]
  }
  return [
    'case',
    // No car in either scenario: "no data", not "no change" (fixture README).
    ['all', ['==', cars, 0], ['==', carsInA, 0]], MAP_COLORS.noData,
    ['interpolate', ['linear'], ['coalesce', ['get', `d${scenario}`], 0],
      -max, MAP_COLORS.fewer, 0, MAP_COLORS.same, max, MAP_COLORS.more],
  ]
}

// Two thin rings around the study area, as in the reference design. They are
// decoration only and carry no data.
function decorRings() {
  const { bbox } = MEDEN_RUDNIK
  const [lon, lat] = [(bbox.west + bbox.east) / 2, (bbox.south + bbox.north) / 2]
  const metresPerDegLat = 111_320
  const metresPerDegLon = metresPerDegLat * Math.cos((lat * Math.PI) / 180)
  return {
    type: 'FeatureCollection' as const,
    features: [650, 950].map((radius) => ({
      type: 'Feature' as const,
      properties: {},
      geometry: {
        type: 'LineString' as const,
        coordinates: Array.from({ length: 129 }, (_, i) => {
          const angle = (i / 128) * 2 * Math.PI
          return [lon + (radius * Math.cos(angle)) / metresPerDegLon, lat + (radius * Math.sin(angle)) / metresPerDegLat]
        }),
      },
    })),
  }
}

// Repaint the basemap's own layers (OpenMapTiles layer ids) in night blue.
// A layer missing from a future style version is simply skipped.
function tintBasemap(map: MapLibreMap) {
  const c = BASEMAP_COLORS
  const paint = (ids: string[], property: Parameters<MapLibreMap['setPaintProperty']>[1], value: string) => {
    for (const id of ids) if (map.getLayer(id)) map.setPaintProperty(id, property, value)
  }
  paint(['background'], 'background-color', c.land)
  paint(['landuse_residential', 'landcover_ice_shelf', 'landcover_glacier'], 'fill-color', c.residential)
  paint(['landcover_wood', 'landuse_park'], 'fill-color', c.park)
  paint(['water'], 'fill-color', c.water)
  paint(['waterway'], 'line-color', c.water)
  paint(['building'], 'fill-color', c.building)
  paint(['highway_path', 'highway_minor', 'highway_motorway_subtle', 'road_pier'], 'line-color', c.road)
  paint(['highway_major_inner', 'highway_major_subtle', 'highway_motorway_inner'], 'line-color', c.majorRoad)
  paint(['highway_major_casing', 'highway_motorway_casing'], 'line-color', c.roadCasing)
  const labels = map.getStyle().layers.filter((l) => l.type === 'symbol' && l.paint && 'text-color' in l.paint)
  paint(labels.map((l) => l.id), 'text-color', c.label)
  paint(labels.map((l) => l.id), 'text-halo-color', c.land)
}

function addBase(map: MapLibreMap) {
  // Put our layers under the basemap's labels so street names stay readable.
  const firstLabel = map.getStyle().layers.find((l) => l.type === 'symbol')?.id

  // OpenMapTiles buildings, extruded to their height from OSM.
  map.addLayer({
    id: 'buildings-3d',
    type: 'fill-extrusion',
    source: 'openmaptiles',
    'source-layer': 'building',
    minzoom: 14,
    paint: {
      'fill-extrusion-color': MAP_COLORS.building,
      'fill-extrusion-height': ['coalesce', ['get', 'render_height'], 6],
      'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
      'fill-extrusion-opacity': 0.8,
    },
  }, firstLabel)

  map.addSource('decor-rings', { type: 'geojson', data: decorRings() })
  map.addLayer({
    id: 'decor-rings',
    type: 'line',
    source: 'decor-rings',
    paint: { 'line-color': MAP_COLORS.area, 'line-width': 1, 'line-opacity': 0.25, 'line-dasharray': [2, 3] },
  }, firstLabel)

  // The study area glows: a soft wide line under a crisp one.
  map.addSource('study-area', { type: 'geojson', data: bboxPolygon(MEDEN_RUDNIK.bbox) })
  map.addLayer({
    id: 'study-area-fill',
    type: 'fill',
    source: 'study-area',
    paint: { 'fill-color': MAP_COLORS.area, 'fill-opacity': 0.05 },
  }, firstLabel)
  map.addLayer({
    id: 'study-area-glow',
    type: 'line',
    source: 'study-area',
    paint: { 'line-color': MAP_COLORS.area, 'line-width': 10, 'line-blur': 8, 'line-opacity': 0.45 },
  }, firstLabel)
  map.addLayer({
    id: 'study-area-outline',
    type: 'line',
    source: 'study-area',
    paint: { 'line-color': MAP_COLORS.area, 'line-width': 1.5 },
  }, firstLabel)

  map.addSource('streets', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
  // Two-way streets have one feature per direction on the same line; the
  // offset puts each direction on its own side so both stay visible.
  // A soft halo in the street's own colour, under the street itself.
  map.addLayer({
    id: 'streets-glow',
    type: 'line',
    source: 'streets',
    layout: { 'line-cap': 'round' },
    paint: { 'line-offset': 2.5, 'line-blur': 6, 'line-opacity': 0.35, 'line-color': MAP_COLORS.noData },
  }, firstLabel)
  map.addLayer({
    id: 'streets',
    type: 'line',
    source: 'streets',
    layout: { 'line-cap': 'round' },
    paint: { 'line-offset': 2.5, 'line-opacity': 0.95, 'line-color': MAP_COLORS.noData },
  }, firstLabel)
  // Invisible wide copy of the streets, so a click doesn't need to hit a thin line.
  map.addLayer({
    id: 'streets-hit',
    type: 'line',
    source: 'streets',
    paint: { 'line-width': 16, 'line-opacity': 0 },
  })
  // The closed street, drawn like a road barrier.
  map.addLayer({
    id: 'streets-closed-casing',
    type: 'line',
    source: 'streets',
    filter: false,
    paint: { 'line-color': '#ffffff', 'line-width': 11 },
  })
  map.addLayer({
    id: 'streets-closed',
    type: 'line',
    source: 'streets',
    filter: false,
    paint: { 'line-color': MAP_COLORS.closure, 'line-width': 7, 'line-dasharray': [1, 0.7] },
  })
}

// Popup for the clicked spot. A two-way street is two edges on the same line
// (X and -X), so every edge under the click gets its own rows.
function streetPopup(edges: Record<string, unknown>[], scenario: ScenarioKey): HTMLElement {
  const box = document.createElement('div')
  const title = document.createElement('strong')
  title.textContent = (edges[0].name as string | null) ?? 'Улица без име'
  const table = document.createElement('table')
  const header = table.insertRow()
  for (const cell of ['', 'Коли', 'Време за улицата']) header.insertCell().textContent = cell
  for (const props of edges) {
    const edgeRow = table.insertRow()
    edgeRow.className = 'popup-edge'
    const edgeCell = edgeRow.insertCell()
    edgeCell.colSpan = 3
    edgeCell.textContent = `${edges.length > 1 ? 'Посока: ' : ''}edge ${props.edge_id} · ${Math.round(props.length_m as number)} м`
    for (const key of scenario === 'A' ? ['A'] : ['A', scenario]) {
      const time = props[`t${key}`]
      const tr = table.insertRow()
      tr.insertCell().textContent = key
      tr.insertCell().textContent = String(props[`v${key}`] ?? '—')
      // null means no car used the street, not zero seconds.
      tr.insertCell().textContent = typeof time === 'number' ? `${Math.round(time)} сек` : '—'
    }
  }
  box.append(title, table)
  return box
}

type Props = {
  streets: StreetFeature[] | undefined
  scenario: ScenarioKey
}

export default function MapView({ streets, scenario }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const scenarioRef = useRef(scenario)
  const popupRef = useRef<Popup | null>(null)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    if (!container.current) return
    const { bbox } = MEDEN_RUDNIK
    const narrow = container.current.clientWidth < 640
    const map = new MapLibreMap({
      container: container.current,
      style: BASEMAP_STYLE,
      center: [(bbox.west + bbox.east) / 2, (bbox.south + bbox.north) / 2],
      zoom: narrow ? 14.2 : 15,
      ...CAMERA,
    })
    map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right')
    map.on('load', () => {
      tintBasemap(map)
      addBase(map)
      setLoaded(true)
    })
    // Click a street to see its numbers (brief §10.3).
    map.on('click', 'streets-hit', (e) => {
      const seen = new Set<string>()
      const edges = (e.features ?? [])
        .map((f) => f.properties)
        .filter((p) => !seen.has(p.edge_id) && seen.add(p.edge_id))
      if (!edges.length) return
      popupRef.current?.remove()
      popupRef.current = new Popup({ maxWidth: '280px' })
        .setLngLat(e.lngLat)
        .setDOMContent(streetPopup(edges, scenarioRef.current))
        .addTo(map)
    })
    map.on('mouseenter', 'streets-hit', () => (map.getCanvas().style.cursor = 'pointer'))
    map.on('mouseleave', 'streets-hit', () => (map.getCanvas().style.cursor = ''))
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [])

  // Street data once both the map and the data are ready.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !loaded || !streets) return
    ;(map.getSource('streets') as GeoJSONSource).setData(flatten(streets))
  }, [loaded, streets])

  // Restyle for the selected scenario; the barrier and its label show only
  // where the street is actually closed.
  useEffect(() => {
    scenarioRef.current = scenario
    // An open popup shows the previous scenario's numbers.
    popupRef.current?.remove()
    const map = mapRef.current
    if (!map || !loaded || !streets) return
    const color = colorBy(scenario, maxChange(streets, scenario))
    map.setPaintProperty('streets', 'line-color', color)
    map.setPaintProperty('streets', 'line-width', widthBy(scenario))
    map.setPaintProperty('streets-glow', 'line-color', color)
    map.setPaintProperty('streets-glow', 'line-width', ['*', 3, widthBy(scenario)])
    const closedHere: FilterSpecification = ['==', ['get', `closed${scenario}`], true]
    map.setFilter('streets', ['!', closedHere])
    map.setFilter('streets-glow', ['!', closedHere])
    map.setFilter('streets-closed', closedHere)
    map.setFilter('streets-closed-casing', closedHere)

    const closed = streets.find((f) => f.properties.closed_in.includes(scenario))
    if (!closed) return
    const points = closed.geometry.coordinates
    const label = document.createElement('div')
    label.className = 'closure-label'
    label.textContent = `Затворено · ${closed.properties.name ?? closed.properties.edge_id}`
    const marker = new Marker({ element: label, anchor: 'bottom', offset: [0, -10] })
      .setLngLat(points[Math.floor(points.length / 2)])
      .addTo(map)
    return () => {
      marker.remove()
    }
  }, [loaded, streets, scenario])

  return <div ref={container} className="map" />
}
