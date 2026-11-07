import { useEffect, useState } from 'react'
import { ROLE_LABELS, type User } from './auth'
import Clock from './Clock'
import { ALL_GROUPS, changeOf, DATA_LEVEL_LABELS, DATA_LEVEL_NOTES, loadComparison, type ComparisonData } from './comparison'
import Legend from './Legend'
import MapView from './MapView'
import Panel from './Panel'
import { CompletionPanel, GroupsPanel, QualityPanel, TimePanel } from './ResultPanels'
import ScenarioSwitch from './ScenarioSwitch'
import { maxChange } from './streetColors'
import TripAccounting from './TripAccounting'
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

type Props = {
  user: User
  onLogOut: () => void
}

export default function App({ user, onLogOut }: Props) {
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
  const changes = comparison?.groups
  // Anything not checked against counts on site gets the warning style.
  const unverified = data !== null && data.data_level !== 'validated'
  const streets = data?.streets?.features
  const sameTrips = changeOf(changes?.[ALL_GROUPS])?.same_trips_completed ?? true

  return (
    <div className="app">
      <MapView streets={streets} scenario={scenario} />

      <header className="topbar">
        <div className="topbar-start">
          <img src="/logo.png" alt="" width="32" height="32" />
          <div>
            <h1 className="brand">MOVA</h1>
            <span className="context">
              {data?.region.name ?? MEDEN_RUDNIK.name} · затваряне: {MEDEN_RUDNIK.closedStreet}
            </span>
          </div>
        </div>
        <ScenarioSwitch selected={scenario} onSelect={setScenario} />
        <div className="topbar-end">
          <span className={`data-level ${unverified ? 'data-level-warn' : ''}`}>
            {data ? DATA_LEVEL_LABELS[data.data_level] : 'Още няма резултати'}
          </span>
          <Clock />
          <div className="account">
            <span className="account-who" title={user.email}>
              <span className="account-email">{user.email}</span>
              <span className="account-role">{ROLE_LABELS[user.role]}</span>
            </span>
            <button type="button" className="account-out" onClick={onLogOut}>Изход</button>
          </div>
        </div>
      </header>

      <aside className="column column-left" aria-label="Данни и пътувания">
        {data && unverified && (
          <Panel title="Ниво на данните" className="notice">
            <p>{DATA_LEVEL_NOTES[data.data_level]}</p>
          </Panel>
        )}
        {result && <TripAccounting metrics={result.groups[ALL_GROUPS]} />}
        {result && <GroupsPanel result={result} changes={changes} />}
        <Legend
          scenario={scenario}
          maxChange={streets ? maxChange(streets, scenario) : 0}
          hasStreetData={!!streets?.some((f) => f.properties.scenarios[scenario])}
        />
      </aside>

      <aside className="column column-right" aria-label={`Показатели за сценарий ${scenario}`}>
        {load.status === 'loading' && <Panel title="Резултати"><p>Зареждам резултатите…</p></Panel>}
        {load.status === 'error' && (
          <Panel title="Резултати" className="error"><p>{load.message}</p></Panel>
        )}
        {data && !result && (
          <Panel title={`Сценарий ${scenario}`}><p>Сценарий {scenario} още не е изчислен.</p></Panel>
        )}
        {result && (
          <>
            <CompletionPanel result={result} change={changes?.[ALL_GROUPS]} baseKey={base?.key ?? 'A'} />
            <TimePanel title="Средно време" field="mean_time_s" result={result} base={base} change={changes?.[ALL_GROUPS]} />
            <TimePanel
              title="P90 време"
              hint="9 от 10 пътувания пристигат за това време или по-бързо"
              field="p90_time_s"
              result={result}
              base={base}
              change={changes?.[ALL_GROUPS]}
            />
            <QualityPanel result={result} />
            {!sameTrips && base && (
              <Panel title="Внимание">
                <p>Завършилите пътувания не са едни и същи в {base.key} и {scenario}. Сравнявай времената внимателно.</p>
              </Panel>
            )}
          </>
        )}
      </aside>
    </div>
  )
}
