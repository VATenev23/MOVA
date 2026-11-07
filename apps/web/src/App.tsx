import { useEffect, useState } from 'react'
import { DATA_LEVEL_LABELS, DATA_LEVEL_NOTES, loadComparison, type ComparisonData } from './comparison'
import ComparisonDock from './ComparisonDock'
import Legend from './Legend'
import MapView from './MapView'
import { maxChange } from './streetColors'
import ScenarioSwitch from './ScenarioSwitch'
import { MEDEN_RUDNIK } from './region'
import type { ScenarioKey } from './scenarios'
import './App.css'

// A real Meden Rudnik run in the agreed contract, until the API serves results.
// The file belongs to the simulation side; see data/regions/meden-rudnik/fixtures/.
import COMPARISON_URL from '../../../data/regions/meden-rudnik/fixtures/comparison.v1.json?url'

type Load =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; data: ComparisonData }

export default function App() {
  const [scenario, setScenario] = useState<ScenarioKey>('B')
  const [load, setLoad] = useState<Load>({ status: 'loading' })

  useEffect(() => {
    let cancelled = false
    loadComparison(COMPARISON_URL)
      .then((data) => !cancelled && setLoad({ status: 'ready', data }))
      .catch((error: Error) => !cancelled && setLoad({ status: 'error', message: error.message }))
    return () => {
      cancelled = true
    }
  }, [])

  const data = load.status === 'ready' ? load.data : null
  const result = data?.scenarios.find((s) => s.key === scenario)
  const comparison = data?.comparisons.find((c) => c.variant === scenario)
  const base = data?.scenarios.find((s) => s.key === comparison?.base)
  // Anything not checked against counts on site gets the warning style.
  const unverified = data !== null && data.data_level !== 'validated'
  const streets = data?.streets?.features

  return (
    <div className="app">
      <MapView streets={streets} scenario={scenario} />

      <header className="glass topbar">
        <div className="topbar-start">
          <h1 className="brand">
            <img src="/logo.png" alt="" width="30" height="30" />
            MOVA
          </h1>
          <span className="context">
            {data?.region.name ?? MEDEN_RUDNIK.name} · Затваряне: {MEDEN_RUDNIK.closedStreet}
          </span>
        </div>
        <ScenarioSwitch selected={scenario} onSelect={setScenario} />
        <div className="topbar-end">
          <span className={`data-level ${unverified ? 'data-level-synthetic' : ''}`}>
            {data ? DATA_LEVEL_LABELS[data.data_level] : 'Още няма резултати'}
          </span>
        </div>
      </header>

      <aside className="side">
        {data && unverified && <p className="glass notice">{DATA_LEVEL_NOTES[data.data_level]}</p>}
        <Legend
          scenario={scenario}
          maxChange={streets ? maxChange(streets, scenario) : 0}
          hasStreetData={!!streets?.some((f) => f.properties.scenarios[scenario])}
        />
      </aside>

      {load.status === 'loading' && (
        <section className="dock"><p className="glass dock-card dock-empty">Зареждам резултатите…</p></section>
      )}
      {load.status === 'error' && (
        <section className="dock"><p className="glass dock-card dock-empty dock-error">{load.message}</p></section>
      )}
      {data && (
        <ComparisonDock scenario={scenario} result={result} base={base} changes={comparison?.groups} />
      )}
    </div>
  )
}
