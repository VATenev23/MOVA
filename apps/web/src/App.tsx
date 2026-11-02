import { useEffect, useState } from 'react'
import { DATA_LEVEL_LABELS, loadComparison, type ComparisonData } from './comparison'
import ComparisonDock from './ComparisonDock'
import Legend from './Legend'
import MapView from './MapView'
import ScenarioSwitch from './ScenarioSwitch'
import { MEDEN_RUDNIK } from './region'
import type { ScenarioKey } from './scenarios'
import { loadTheme, saveTheme, type Theme } from './theme'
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
  const [theme, setTheme] = useState<Theme>(loadTheme)

  useEffect(() => {
    let cancelled = false
    loadComparison(COMPARISON_URL)
      .then((data) => !cancelled && setLoad({ status: 'ready', data }))
      .catch((error: Error) => !cancelled && setLoad({ status: 'error', message: error.message }))
    return () => {
      cancelled = true
    }
  }, [])

  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light'
    setTheme(next)
    saveTheme(next)
  }

  const data = load.status === 'ready' ? load.data : null
  const result = data?.scenarios.find((s) => s.key === scenario)
  const comparison = data?.comparisons.find((c) => c.variant === scenario)
  const base = data?.scenarios.find((s) => s.key === comparison?.base)
  const isSynthetic = data?.data_level === 'synthetic fixture'

  return (
    <div className="app" data-theme={theme}>
      <MapView theme={theme} />

      <header className="glass topbar">
        <div className="topbar-start">
          <h1 className="brand">
            <img src="/logo.png" alt="" width="30" height="30" />
            MOVA
          </h1>
          <span className="context">
            {MEDEN_RUDNIK.name} · Затваряне: {MEDEN_RUDNIK.closedStreet}
          </span>
        </div>
        <ScenarioSwitch selected={scenario} onSelect={setScenario} />
        <div className="topbar-end">
          <span className={`data-level ${isSynthetic ? 'data-level-synthetic' : ''}`}>
            {data ? DATA_LEVEL_LABELS[data.data_level] : 'Още няма резултати'}
          </span>
          <button type="button" className="theme-toggle" onClick={toggleTheme}>
            {theme === 'light' ? 'Тъмна' : 'Светла'}
          </button>
        </div>
      </header>

      <aside className="side">
        {isSynthetic && (
          <p className="glass notice">
            Числата са от изкуствена тестова мрежа (Stage 0), не от Меден рудник.
            Картата показва района, който ще моделираме.
          </p>
        )}
        <Legend />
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
