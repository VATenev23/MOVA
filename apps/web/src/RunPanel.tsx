import { useEffect, useMemo, useState } from 'react'
import Panel from './Panel'
import {
  choicesOf,
  fetchCatalog,
  cancelRun,
  fetchExperiment,
  FINISHED,
  JOB_STATUS_LABELS,
  listRegions,
  startRun,
  type Catalog,
  type Experiment,
} from './runs'

const POLL_MS = 1500

type Props = {
  region: string
  onSucceeded: (experiment: Experiment) => void
}

// Pick an intervention, run A/B/C on the workers, follow the progress.
export default function RunPanel({ region, onSucceeded }: Props) {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [choice, setChoice] = useState(0)
  const [run, setRun] = useState<Experiment | null>(null)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const [hasTransit, setHasTransit] = useState(false)
  const [withBuses, setWithBuses] = useState(false)

  // The bus switch shows only for a region with bus lines. If the API can't
  // say, it stays hidden and runs are exactly as without buses.
  useEffect(() => {
    let cancelled = false
    listRegions()
      .then((regions) => !cancelled && setHasTransit(regions.some((r) => r.slug === region && r.has_transit === true)))
      .catch(() => !cancelled && setHasTransit(false))
    return () => {
      cancelled = true
    }
  }, [region])

  useEffect(() => {
    let cancelled = false
    fetchCatalog(region)
      .then((c) => !cancelled && setCatalog(c))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [region])

  const choices = useMemo(() => (catalog ? choicesOf(catalog) : []), [catalog])
  const running = run !== null && !FINISHED.includes(run.status)

  // Ask the API about the run until every job has finished.
  useEffect(() => {
    if (!run || FINISHED.includes(run.status)) return
    const timer = window.setTimeout(() => {
      fetchExperiment(run.id)
        .then((next) => {
          setRun(next)
          if (next.status === 'succeeded') onSucceeded(next)
        })
        .catch((e: Error) => setError(e.message))
    }, POLL_MS)
    return () => window.clearTimeout(timer)
  }, [run, onSucceeded])

  async function cancel() {
    if (!run) return
    setError('')
    try {
      setRun(await cancelRun(run.id))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function start() {
    setError('')
    setStarting(true)
    try {
      setRun(await startRun(region, choices[choice].codes, hasTransit && withBuses))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setStarting(false)
    }
  }

  const picked = choices[choice]

  return (
    <Panel title="Нов вариант" aside={run ? `${run.done} от ${run.total}` : undefined} className="run">
      <label className="run-field">
        Намеса към затварянето
        <select
          value={choice}
          onChange={(e) => setChoice(Number(e.target.value))}
          disabled={!catalog || running || starting}
        >
          {choices.map((c, i) => (
            <option key={c.codes.join('+') || 'none'} value={i}>
              {c.codes.length ? `${c.codes.join(' + ')} · ` : ''}{c.label}
            </option>
          ))}
        </select>
      </label>
      {picked?.understated && (
        <p className="run-note">
          Маршрутите се избират преди пускането, затова ефектът от светофар или предимство може да е подценен.
        </p>
      )}
      {hasTransit && (
        <label className="run-check">
          <input
            type="checkbox"
            checked={withBuses}
            onChange={(e) => setWithBuses(e.target.checked)}
            disabled={running || starting}
          />
          С автобуси (линии 9 и Б12)
        </label>
      )}
      {hasTransit && withBuses && (
        <p className="run-note">
          Автобусите заемат място по улиците, затова пускане с автобуси се сравнява само с пускане с автобуси.
        </p>
      )}
      <button
        type="button"
        className="run-button"
        onClick={start}
        disabled={!catalog || running || starting}
      >
        {running || starting ? 'Изчислява се…' : 'Пусни'}
      </button>
      {running && (
        <button type="button" className="run-cancel" onClick={cancel}>Отмени</button>
      )}

      {run && (
        <ul className="run-jobs" aria-live="polite">
          {run.jobs.map((job) => (
            <li key={job.key} className={`run-job run-${job.status}`}>
              <span className="tab-key">{job.key}</span>
              <span className="run-job-label">{job.label}</span>
              <span className="run-job-status">
                {JOB_STATUS_LABELS[job.status]}
                {job.worker && <span className="run-job-worker"> · {job.worker}</span>}
              </span>
              {job.status === 'failed' && (
                <span className="run-job-error">
                  {job.error_code}{job.error_message ? `: ${job.error_message.slice(0, 200)}` : ''}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {run?.status === 'queued' && run.done === 0 && (
        <p className="run-note">Чака свободен работник. Ако нищо не става, провери дали работникът е пуснат.</p>
      )}
      {run?.status === 'cancelled' && <p className="run-note">Пускането е отменено. Няма сравнение.</p>}
      {run?.status === 'failed' && (
        <p className="run-error">Някое пускане не завърши, затова няма сравнение. Причината е до него.</p>
      )}
      {error && <p className="run-error" role="alert">{error}</p>}
    </Panel>
  )
}
