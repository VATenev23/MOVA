import { useCallback, useEffect, useState } from 'react'
import { ROLE_LABELS, type User } from './auth'
import Clock from './Clock'
import { ALL_GROUPS, changeOf, DATA_LEVEL_LABELS, DATA_LEVEL_NOTES, loadComparison, type ComparisonData } from './comparison'
import DataPanel from './DataPanel'
import EmissionsPanel from './EmissionsPanel'
import Legend from './Legend'
import MapView from './MapView'
import Panel from './Panel'
import { CompletionPanel, GroupsPanel, QualityPanel, TimePanel } from './ResultPanels'
import ScenarioSwitch from './ScenarioSwitch'
import { maxChange } from './streetColors'
import TimeProfilePanel from './TimeProfilePanel'
import TransitPanel, { MissedStopsWarning } from './TransitPanel'
import TripAccounting from './TripAccounting'
import { MEDEN_RUDNIK } from './region'
import RunPanel from './RunPanel'
import { fetchComparison, fetchShared, listExperiments, type Experiment, type SharedExperiment } from './runs'
import type { ScenarioKey } from './scenarios'
import SharePanel from './SharePanel'
import VariantsPanel from './VariantsPanel'
import WorkersPanel from './WorkersPanel'
import './App.css'

// A real Meden Rudnik run in the agreed contract, shown until the user has a
// run of their own in the database. The file belongs to the simulation side;
// see data/regions/meden-rudnik/fixtures/.
import COMPARISON_URL from '../../../data/regions/meden-rudnik/fixtures/comparison.v1.json?url'

// Where the numbers on screen come from: the committed example file, a run in
// the database, or a run someone shared through a read-only link.
type Source =
  | { kind: 'file' }
  | { kind: 'run'; experiment: Experiment }
  | { kind: 'shared'; experiment: SharedExperiment }
  | { kind: 'variant'; experiment: Experiment; name: string } // a finalist of „Намери варианти“

// Who is looking: a logged-in user, or a guest with a share link (read-only, no login).
export type Viewer = { kind: 'user'; user: User; onLogOut: () => void } | { kind: 'guest'; token: string }

type Load =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; data: ComparisonData; source: Source }

const REGION = 'meden-rudnik'

// A guest gets the shared run; a user their latest finished run, or the example file when there is none yet.
async function initialResults(viewer: Viewer): Promise<{ data: ComparisonData; source: Source }> {
  if (viewer.kind === 'guest') {
    const { experiment, data } = await fetchShared(viewer.token)
    return { data, source: { kind: 'shared', experiment } }
  }
  try {
    const latest = (await listExperiments()).find((e) => e.kind === 'compare' && e.status === 'succeeded')
    if (latest) return { data: await fetchComparison(latest.id), source: { kind: 'run', experiment: latest } }
  } catch {
    // The API can't give a run right now: the example file still shows something honest.
  }
  return { data: await loadComparison(COMPARISON_URL), source: { kind: 'file' } }
}

type Props = {
  viewer: Viewer
}

export default function App({ viewer }: Props) {
  const [scenario, setScenario] = useState<ScenarioKey>('B')
  const [load, setLoad] = useState<Load>({ status: 'loading' })

  useEffect(() => {
    let cancelled = false
    initialResults(viewer)
      .then(({ data, source }) => {
        if (cancelled) return
        setLoad({ status: 'ready', data, source })
        if (data.scenarios.some((s) => s.key === 'C')) setScenario('C')
      })
      .catch((error: Error) => !cancelled && setLoad({ status: 'error', message: error.message }))
    return () => {
      cancelled = true
    }
  }, [viewer])

  // A run finished: show its comparison, and C if it has one.
  // A finalist from „Намери варианти“: its A / B / C at the assumed traffic.
  const showFinalist = useCallback((data: ComparisonData, experiment: Experiment, name: string) => {
    setLoad({ status: 'ready', data, source: { kind: 'variant', experiment, name } })
    setScenario('C')
  }, [])

  const showRun = useCallback((experiment: Experiment) => {
    fetchComparison(experiment.id)
      .then((data) => {
        setLoad({ status: 'ready', data, source: { kind: 'run', experiment } })
        setScenario(data.scenarios.some((s) => s.key === 'C') ? 'C' : 'B')
      })
      .catch((error: Error) => setLoad({ status: 'error', message: error.message }))
  }, [])

  const data = load.status === 'ready' ? load.data : null
  const source = load.status === 'ready' ? load.source : null
  const result = data?.scenarios.find((s) => s.key === scenario)
  // C is judged against the closure B, not the old baseline (brief §4); B against A.
  const comparison =
    data?.comparisons.find((c) => c.variant === scenario && c.base === 'B') ??
    data?.comparisons.find((c) => c.variant === scenario)
  const base = data?.scenarios.find((s) => s.key === comparison?.base)
  const changes = comparison?.groups
  // Anything not checked against counts on site gets the warning style.
  const unverified = data !== null && data.data_level !== 'validated'
  const streets = data?.streets?.features
  const sameTrips = changeOf(changes?.[ALL_GROUPS])?.same_trips_completed ?? true

  return (
    <div className="app">
      <MapView streets={streets} scenario={scenario} transit={result?.transit} />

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
        <ScenarioSwitch
          selected={scenario}
          onSelect={setScenario}
          available={data ? data.scenarios.map((r) => r.key) : ['A', 'B', 'C']}
        />
        <div className="topbar-end">
          <span className={`data-level ${unverified ? 'data-level-warn' : ''}`}>
            {data ? DATA_LEVEL_LABELS[data.data_level] : 'Още няма резултати'}
          </span>
          <Clock />
          {viewer.kind === 'user' ? (
            <div className="account">
              <span className="account-who" title={viewer.user.email}>
                <span className="account-email">{viewer.user.email}</span>
                <span className="account-role">{ROLE_LABELS[viewer.user.role]}</span>
              </span>
              <button type="button" className="account-out" onClick={viewer.onLogOut}>Изход</button>
            </div>
          ) : (
            <div className="account">
              <span className="account-who">
                <span className="account-email">Само за четене</span>
                <span className="account-role">споделен резултат</span>
              </span>
              <a className="account-out" href="/">Вход</a>
            </div>
          )}
        </div>
      </header>

      <aside className="column column-left" aria-label="Данни и пътувания">
        {data && unverified && (
          <Panel title="Ниво на данните" className="notice">
            <p>{DATA_LEVEL_NOTES[data.data_level]}</p>
          </Panel>
        )}
        {result && <TripAccounting metrics={result.groups[ALL_GROUPS]} />}
        {result && <GroupsPanel result={result} changes={changes} baseKey={base?.key} />}
        {result && <TimeProfilePanel result={result} base={base} />}
        <Legend
          scenario={scenario}
          maxChange={streets ? maxChange(streets, scenario) : 0}
          hasStreetData={!!streets?.some((f) => f.properties.scenarios[scenario])}
          transit={result?.transit}
        />
        {data && <DataPanel data={data} />}
      </aside>

      <aside className="column column-right" aria-label={`Показатели за сценарий ${scenario}`}>
        {viewer.kind === 'user' && <RunPanel region={REGION} onSucceeded={showRun} />}
        {viewer.kind === 'user' && <VariantsPanel region={REGION} onShowFinalist={showFinalist} />}
        {viewer.kind === 'user' && <WorkersPanel />}
        {source && <SourceNote source={source} variant={result?.interventions} />}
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
            <EmissionsPanel result={result} base={base} />
            <QualityPanel result={result} />
            <MissedStopsWarning result={result} />
            {!sameTrips && base && (
              <Panel title="Внимание">
                <p>Завършилите пътувания не са едни и същи в {base.key} и {scenario}. Сравнявай времената внимателно.</p>
              </Panel>
            )}
            <TransitPanel result={result} base={base} changes={comparison?.transit} />
          </>
        )}
        {data && (
          <SharePanel data={data} runId={source?.kind === 'run' ? source.experiment.id : undefined} />
        )}
      </aside>
    </div>
  )
}

type SourceNoteProps = {
  source: Source
  variant: ComparisonData['scenarios'][number]['interventions']
}

// Says where the numbers come from, so an example is never mistaken for a new run.
function SourceNote({ source, variant }: SourceNoteProps) {
  if (source.kind === 'file') {
    return (
      <p className="source-note">
        Показан е запазен пример (A и B от файл). Натисни „Пусни“ за изчисление от базата.
      </p>
    )
  }
  const short = { dateStyle: 'short', timeStyle: 'short' } as const
  if (source.kind === 'variant') {
    const when = new Date(source.experiment.finished_at ?? source.experiment.created_at)
    return (
      <p className="source-note">
        Финалист {source.name} от търсене на {when.toLocaleString('bg-BG', short)} · трафик 1,0 · seed 42
      </p>
    )
  }
  if (source.kind === 'shared') {
    const { experiment } = source
    return (
      <p className="source-note">
        Споделено пускане
        {experiment.finished_at ? ` от ${new Date(experiment.finished_at).toLocaleString('bg-BG', short)}` : ''}
        {experiment.interventions.length ? ` · C: ${experiment.interventions.join(' + ')}` : ''}
        {' · само за четене, линкът важи до '}
        {new Date(experiment.expires_at).toLocaleString('bg-BG', short)}
      </p>
    )
  }
  const when = new Date(source.experiment.finished_at ?? source.experiment.created_at)
  return (
    <p className="source-note">
      Пускане от {when.toLocaleString('bg-BG', { dateStyle: 'short', timeStyle: 'short' })}
      {variant?.length ? ` · C: ${variant.map((i) => i.id + (i.variant ?? '')).join(' + ')}` : ''}
      {source.experiment.with_buses ? ' · с автобуси' : ''}
    </p>
  )
}
