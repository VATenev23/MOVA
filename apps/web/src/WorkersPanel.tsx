import { useEffect, useState } from 'react'
import Panel from './Panel'
import { listWorkers, type WorkerInfo } from './runs'

const POLL_MS = 3000

function seconds(s: number): string {
  if (s < 60) return `${Math.round(s)} сек`
  if (s < 3600) return `${Math.floor(s / 60)} мин`
  if (s < 86400) return `${Math.floor(s / 3600)} ч`
  return `${Math.floor(s / 86400)} дни`
}

// The API writes traffic levels with a dot ("трафик 0.8"); the screen uses the Bulgarian comma.
const bg = (label: string) => label.replace(/(\d)\.(\d)/g, '$1,$2')

// The distributed part, made visible (brief §11, §22): which machines are online
// and what each one computes right now. Data from GET /api/workers (apps/api monitor.py).
export default function WorkersPanel() {
  const [workers, setWorkers] = useState<WorkerInfo[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    let timer = 0
    const poll = () => {
      listWorkers()
        .then((w) => {
          if (cancelled) return
          setWorkers(w)
          setError('')
        })
        .catch((e: Error) => !cancelled && setError(e.message))
        .finally(() => {
          if (!cancelled) timer = window.setTimeout(poll, POLL_MS)
        })
    }
    poll()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [])

  const online = workers?.filter((w) => w.online) ?? []
  return (
    <Panel
      title="Работници"
      aside={workers ? `${online.length} на линия` : undefined}
      className="workers"
    >
      {workers && workers.length === 0 && <p className="run-note">Още няма регистриран работник.</p>}
      {workers && workers.length > 0 && (
        <ul className="workers-list" aria-live="polite">
          {workers.map((w) => (
            <li key={w.name} className={`worker ${w.online ? 'worker-online' : 'worker-offline'}`}>
              <span className="worker-dot" aria-hidden="true" />
              <span className="worker-name">{w.name}</span>
              <span className="worker-state">
                {!w.online
                  ? w.last_seen_s === null ? 'не е влизал' : `не отговаря от ${seconds(w.last_seen_s)}`
                  : w.current
                    ? `смята ${bg(w.current.label)} · ${seconds(w.current.running_s)}`
                    : 'свободен, чака задача'}
              </span>
              <span className="worker-count">{w.jobs_last_hour} задачи за последния час</span>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="run-error" role="alert">{error}</p>}
    </Panel>
  )
}
