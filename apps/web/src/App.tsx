import { useState } from 'react'
import Legend from './Legend'
import MapView from './MapView'
import MetricsPanel from './MetricsPanel'
import ScenarioSwitch from './ScenarioSwitch'
import { MEDEN_RUDNIK } from './region'
import type { ScenarioKey } from './scenarios'
import './App.css'

export default function App() {
  const [scenario, setScenario] = useState<ScenarioKey>('B')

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
        <span className="data-level">Още няма резултати</span>
      </header>
      <main className="workspace">
        <MapView />
        <div className="overlay overlay-top-left">
          <ScenarioSwitch selected={scenario} onSelect={setScenario} />
        </div>
        <div className="overlay overlay-top-right">
          {/* No simulation results reach the web app yet, so every scenario is empty. */}
          <MetricsPanel scenario={scenario} metrics={null} />
        </div>
        <div className="overlay overlay-bottom-left">
          <Legend />
        </div>
      </main>
    </div>
  )
}
