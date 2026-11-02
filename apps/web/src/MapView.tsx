import { useEffect, useRef } from 'react'
import { MapLibreMap, NavigationControl, setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { MEDEN_RUDNIK, bboxPolygon } from './region'
import type { Theme } from './theme'

// MapLibre finds its worker file next to its own script, but Vite bundles that
// script elsewhere. Point it at the worker file explicitly (dev and build).
setWorkerUrl(workerUrl)

// Free OpenStreetMap-based basemaps, no API key. Their styles carry the OSM attribution.
const BASEMAP_STYLES: Record<Theme, string> = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
}

// Same as --accent and --building in index.css: MapLibre paint can't read CSS variables.
const MAP_COLORS: Record<Theme, { area: string; building: string }> = {
  light: { area: '#5b5bd6', building: '#d3d9e4' },
  dark: { area: '#8b8bff', building: '#232a42' },
}

// Tilted 3D view over the study area.
const CAMERA = { pitch: 55, bearing: -20 }

function addOverlays(map: MapLibreMap, theme: Theme) {
  const colors = MAP_COLORS[theme]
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
      'fill-extrusion-color': colors.building,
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
    paint: { 'fill-color': colors.area, 'fill-opacity': 0.06 },
  }, firstLabel)
  map.addLayer({
    id: 'study-area-outline',
    type: 'line',
    source: 'study-area',
    paint: { 'line-color': colors.area, 'line-width': 2.5, 'line-dasharray': [3, 2] },
  })
}

export default function MapView({ theme }: { theme: Theme }) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const themeRef = useRef(theme)

  useEffect(() => {
    if (!container.current) return
    const { bbox } = MEDEN_RUDNIK
    const narrow = container.current.clientWidth < 640
    const map = new MapLibreMap({
      container: container.current,
      style: BASEMAP_STYLES[themeRef.current],
      center: [(bbox.west + bbox.east) / 2, (bbox.south + bbox.north) / 2],
      zoom: narrow ? 14.2 : 15,
      ...CAMERA,
    })
    map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right')
    // Fires for the first style and again after every theme switch.
    map.on('style.load', () => addOverlays(map, themeRef.current))
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [])

  useEffect(() => {
    if (themeRef.current === theme) return
    themeRef.current = theme
    mapRef.current?.setStyle(BASEMAP_STYLES[theme])
  }, [theme])

  return <div ref={container} className="map" />
}
