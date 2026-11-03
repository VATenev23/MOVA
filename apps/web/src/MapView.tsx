import { useEffect, useRef } from 'react'
import type { FeatureCollection, LineString } from 'geojson'
import { MapLibreMap, Marker, NavigationControl, setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { MEDEN_RUDNIK, bboxPolygon } from './region'

// MapLibre finds its worker file next to its own script, but Vite bundles that
// script elsewhere. Point it at the worker file explicitly (dev and build).
setWorkerUrl(workerUrl)

// Free OpenStreetMap-based basemap, no API key. Its style carries the OSM attribution.
const BASEMAP_STYLE = 'https://tiles.openfreemap.org/styles/positron'

// Same as --map-area in index.css: MapLibre paint can't read CSS variables.
const AREA_COLOR = '#5b5bd6'
const BUILDING_COLOR = '#d3d9e4'
const CLOSURE_INK = '#1e2140' // dashes on a white casing, like a road barrier

// The closed section from OpenStreetMap, made by scripts/fetch_closure.py.
const CLOSURE_URL = '/regions/meden-rudnik/closure.geojson'

// Tilted 3D view over the study area.
const CAMERA = { pitch: 55, bearing: -20 }

function addOverlays(map: MapLibreMap) {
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
      'fill-extrusion-color': BUILDING_COLOR,
      'fill-extrusion-height': ['coalesce', ['get', 'render_height'], 6],
      'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
      'fill-extrusion-opacity': 0.85,
    },
  }, firstLabel)

  map.addSource('study-area', { type: 'geojson', data: bboxPolygon(MEDEN_RUDNIK.bbox) })
  map.addLayer({
    id: 'study-area-fill',
    type: 'fill',
    source: 'study-area',
    paint: { 'fill-color': AREA_COLOR, 'fill-opacity': 0.06 },
  }, firstLabel)
  map.addLayer({
    id: 'study-area-outline',
    type: 'line',
    source: 'study-area',
    paint: { 'line-color': AREA_COLOR, 'line-width': 2.5, 'line-dasharray': [3, 2] },
  })
}

// The street closed in scenario B, drawn as a barrier with a label on top.
async function addClosure(map: MapLibreMap) {
  const response = await fetch(CLOSURE_URL)
  if (!response.ok) throw new Error(`${CLOSURE_URL}: ${response.status}`)
  const closure = (await response.json()) as FeatureCollection<LineString>

  map.addSource('closure', { type: 'geojson', data: closure })
  map.addLayer({
    id: 'closure-casing',
    type: 'line',
    source: 'closure',
    layout: { 'line-cap': 'round' },
    paint: { 'line-color': '#ffffff', 'line-width': 11 },
  })
  map.addLayer({
    id: 'closure-line',
    type: 'line',
    source: 'closure',
    paint: { 'line-color': CLOSURE_INK, 'line-width': 7, 'line-dasharray': [1, 0.7] },
  })

  const street = closure.features[0]
  const points = street.geometry.coordinates
  const label = document.createElement('div')
  label.className = 'closure-label'
  label.textContent = `Затворено · ${street.properties?.name} · ${street.properties?.length_m} м`
  new Marker({ element: label, anchor: 'bottom', offset: [0, -10] })
    .setLngLat(points[Math.floor(points.length / 2)] as [number, number])
    .addTo(map)
}

export default function MapView() {
  const container = useRef<HTMLDivElement>(null)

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
      addOverlays(map)
      addClosure(map).catch((error) => console.error('Closure not drawn:', error))
    })
    return () => map.remove()
  }, [])

  return <div ref={container} className="map" />
}
