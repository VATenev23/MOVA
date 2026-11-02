import { useEffect, useRef } from 'react'
import { MapLibreMap, NavigationControl, setWorkerUrl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { MEDEN_RUDNIK, bboxPolygon } from './region'

// MapLibre finds its worker file next to its own script, but Vite bundles that
// script elsewhere. Point it at the worker file explicitly (dev and build).
setWorkerUrl(workerUrl)

// Free OpenStreetMap-based basemap, no API key. Its style carries the OSM attribution.
const BASEMAP_STYLE = 'https://tiles.openfreemap.org/styles/dark'

// Same as --roadwork in index.css: MapLibre paint properties can't read CSS variables.
const STUDY_AREA_COLOR = '#f5c518'

export default function MapView() {
  const container = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!container.current) return
    const { bbox } = MEDEN_RUDNIK
    const map = new MapLibreMap({
      container: container.current,
      style: BASEMAP_STYLE,
      bounds: [[bbox.west, bbox.south], [bbox.east, bbox.north]],
      fitBoundsOptions: { padding: 40 },
    })
    map.addControl(new NavigationControl({ showCompass: false }))

    map.on('load', () => {
      map.addSource('study-area', { type: 'geojson', data: bboxPolygon(bbox) })
      map.addLayer({
        id: 'study-area-fill',
        type: 'fill',
        source: 'study-area',
        paint: { 'fill-color': STUDY_AREA_COLOR, 'fill-opacity': 0.04 },
      })
      map.addLayer({
        id: 'study-area-outline',
        type: 'line',
        source: 'study-area',
        paint: { 'line-color': STUDY_AREA_COLOR, 'line-width': 2, 'line-dasharray': [3, 2] },
      })
    })

    return () => map.remove()
  }, [])

  return <div ref={container} className="map" />
}
