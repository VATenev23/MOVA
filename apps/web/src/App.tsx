import { useEffect, useState } from 'react'
import { DATA_LEVEL_LABELS, loadComparison, type ComparisonData } from './comparison'
import Legend from './Legend'
import MapView from './MapView'
import MetricsPanel from './MetricsPanel'
import ScenarioSwitch from './ScenarioSwitch'
import { MEDEN_RUDNIK } from './region'
import type { ScenarioKey } from './scenarios'
import './App.css'

// Real Stage 0 output on a synthetic network, until the API serves results.
// Rebuild it with apps/web/scripts/make_stage0_fixture.py.
const COMPARISON_URL = '/fixtures/stage0-two-routes.json'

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
  const isSynthetic = data?.data_level === 'synthetic fixture'

  return (
    <div className="app">
      <header className="topbar">
        <h1 className="brand">
          <img src="/logo.png" alt="" width="28" height="28" />
          MOVA
        </h1>
        <span className="context">
          {MEDEN_RUDNIK.name}
          <span className="context-sep" aria-hidden="true" />
          Затваряне: {MEDEN_RUDNIK.closedStreet}
        </span>
        <span className={`data-level ${isSynthetic ? 'data-level-synthetic' : ''}`}>
          {data ? DATA_LEVEL_LABELS[data.data_level] : 'Още няма резултати'}
        </span>
      </header>
      <main className="workspace">
        <MapView />
        <div className="overlay overlay-top-left">
          <ScenarioSwitch selected={scenario} onSelect={setScenario} />
        </div>
        <div className="overlay overlay-top-right">
          {load.status === 'loading' && <p className="float-card metric-empty">Зареждам резултатите…</p>}
          {load.status === 'error' && (
            <p className="float-card metric-empty metric-error">{load.message}</p>
          )}
          {data && (
            <>
              {isSynthetic && (
                <p className="float-card notice">
                  Числата са от изкуствена тестова мрежа (Stage 0), не от Меден рудник.
                  Картата показва района, който ще моделираме.
                </p>
              )}
              <MetricsPanel
                scenario={scenario}
                result={result}
                base={base}
                changes={comparison?.groups}
              />
            </>
          )}
        </div>
        <div className="overlay overlay-bottom-left">
          <Legend />
        </div>
      </main>
    </div>
  )
}
