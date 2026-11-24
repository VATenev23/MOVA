import { useEffect, useMemo, useState } from 'react'
import type { ComparisonData } from './comparison'
import Panel from './Panel'
import { groupLabel } from './groups'
import { cancelRun, fetchCatalog, fetchExperiment, FINISHED, listExperiments, type Catalog, type Experiment } from './runs'
import {
  fetchFinalistComparison,
  fetchVariants,
  itemsOf,
  level,
  LEVELS,
  outOfRangeLevels,
  plannedRuns,
  seconds,
  startSearch,
  whyNever,
  type Finalist,
  type VariantsData,
} from './variants'

const POLL_MS = 2000

type Props = {
  region: string
  // Show one finalist's A / B / C on the map and in the panels.
  onShowFinalist: (data: ComparisonData, search: Experiment, name: string) => void
}

// „Намери варианти“ (brief §9, week-3 plan): the form with the number of runs,
// progress as completed / total, the finalist cards and why the others lost.
export default function VariantsPanel({ region, onShowFinalist }: Props) {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [search, setSearch] = useState<Experiment | null>(null)
  const [result, setResult] = useState<VariantsData | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // The catalog for the run count, and the latest search, so a reload picks up where it was.
  useEffect(() => {
    let cancelled = false
    Promise.all([fetchCatalog(region), listExperiments()])
      .then(([c, experiments]) => {
        if (cancelled) return
        setCatalog(c)
        const latest = experiments.find((e) => e.kind === 'find_variants' && e.region === region)
        if (latest) setSearch(latest)
      })
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [region])

  const running = search !== null && !FINISHED.includes(search.status)

  useEffect(() => {
    if (!search) return
    if (search.status === 'succeeded') {
      let cancelled = false
      fetchVariants(search.id)
        .then((data) => !cancelled && setResult(data))
        .catch((e: Error) => !cancelled && setError(e.message))
      return () => {
        cancelled = true
      }
    }
    if (FINISHED.includes(search.status)) return
    const timer = window.setTimeout(() => {
      fetchExperiment(search.id).then(setSearch).catch((e: Error) => setError(e.message))
    }, POLL_MS)
    return () => window.clearTimeout(timer)
  }, [search])

  const planned = useMemo(() => (catalog ? plannedRuns(catalog) : null), [catalog])

  async function cancel() {
    if (!search) return
    setError('')
    try {
      setSearch(await cancelRun(search.id))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function start() {
    setBusy(true)
    setError('')
    setResult(null)
    try {
      setSearch(await startSearch(region))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function show(name: string) {
    if (!search) return
    setError('')
    try {
      onShowFinalist(await fetchFinalistComparison(search.id, name), search, name)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <Panel
      title="Намери варианти"
      aside={search && running ? `етап ${search.stage ?? 1} от 2` : undefined}
      className="variants"
    >
      {planned && (
        <p className="run-note variants-plan">
          Пробва {planned.candidates} намеси и двойки при трафик {LEVELS.map(level).join(' / ')} от допуснатия:{' '}
          {planned.stage1} пускания, после до {planned.stage2Max} повторни за финалистите. Затварянето остава във
          всеки вариант.
        </p>
      )}
      <button type="button" className="run-button" onClick={start} disabled={!catalog || running || busy}>
        {running || busy ? 'Търси…' : 'Намери варианти'}
      </button>

      {search && running && (
        <button type="button" className="run-cancel" onClick={cancel}>Отмени търсенето</button>
      )}
      {search && running && <Progress search={search} />}
      {search?.status === 'failed' && <p className="run-error">Търсенето не завърши.</p>}
      {search?.status === 'cancelled' && <p className="run-error">Търсенето е отменено.</p>}
      {result && search && <Result data={result} onShow={show} />}
      {error && <p className="run-error" role="alert">{error}</p>}
    </Panel>
  )
}

function Progress({ search }: { search: Experiment }) {
  const share = search.total ? search.done / search.total : 0
  return (
    <div className="variants-progress" aria-live="polite">
      <div className="variants-bar" role="progressbar" aria-valuemin={0} aria-valuemax={search.total}
        aria-valuenow={search.done} aria-label="Завършени пускания">
        <span style={{ width: `${Math.round(share * 100)}%` }} />
      </div>
      <p className="run-note">
        {search.done} от {search.total} пускания
        {search.stage === 2 ? ' · повторни пускания на финалистите с още два seed-а' : ' · всички кандидати'}
      </p>
      {search.done === 0 && (
        <p className="run-note">Чака свободен работник. Ако нищо не става, провери дали работникът е пуснат.</p>
      )}
    </div>
  )
}

function Result({ data, onShow }: { data: VariantsData; onShow: (name: string) => void }) {
  const outOfRange = outOfRangeLevels(data)
  const finalistNames = new Set(data.finalists.map((f) => f.name))
  const others = data.stage1.filter((v) => !finalistNames.has(v.name))
  return (
    <div className="variants-result">
      {data.finalists.length === 0 ? (
        <p className="variants-none">
          {data.stage1.some((v) => v.valid)
            ? 'Нито една намеса не е по-добра от само затварянето (B).'
            : 'Нито една намеса не мина проверката там, където B мина.'}
        </p>
      ) : (
        data.finalists.map((f) => <FinalistCard key={f.name} data={data} finalist={f} onShow={onShow} />)
      )}

      {outOfRange.length > 0 && (
        <p className="run-note">
          При трафик {outOfRange.map(level).join(', ')} дори само затварянето (B) не минава проверката. Там
          моделът е извън обхвата си и тези пускания не съдят никого.
        </p>
      )}

      <details className="variants-others">
        <summary>Защо не другите ({others.length + data.rejected_before_running.length})</summary>
        <ul>
          {others.map((v) => (
            <li key={v.name}>
              <strong>{v.name}</strong>{' '}
              {!v.valid
                ? `никога не се препоръчва: ${whyNever(data, v.name).join('; ') || 'няма сравнимо пускане'}`
                : v.dominated_by === 'B'
                  ? `не е по-добро от само затварянето (средно ${seconds(v.mean_change_s ?? 0)} спрямо B)`
                  : `${v.dominated_by} е поне толкова добро по всичко и по-добро в нещо`}
            </li>
          ))}
          {data.rejected_before_running.map((r) => (
            <li key={r.name}>
              <strong>{r.name}</strong> не е пускано: {r.reason.replace(/^.*are not combined: /, '')}
            </li>
          ))}
        </ul>
      </details>

      <ul className="variants-limits">
        {data.limits.map((limit) => <li key={limit}>{limit}</li>)}
      </ul>
      <p className="run-note">
        {data.runs.length} пускания за {Math.round(data.wall_time_s)} сек. Работен модел: трафикът е допуснат.
      </p>
    </div>
  )
}

function FinalistCard({ data, finalist: f, onShow }: { data: VariantsData; finalist: Finalist; onShow: (name: string) => void }) {
  const items = itemsOf(data, f.name)
  const allFaster = f.faster_in_runs === f.compared_runs
  return (
    <article className={`finalist ${f.confirmed ? '' : 'finalist-dropped'}`}>
      <h3 className="finalist-title">
        <span className="tab-key">{f.name}</span> {items.map((i) => i.label).join(' + ')}
      </h3>
      {f.labels.length > 0 && <p className="finalist-labels">{f.labels.join(' · ')}</p>}
      <dl className="finalist-numbers">
        <dt>Средно време спрямо B</dt>
        <dd>{f.mean_change_s === null ? '—' : seconds(f.mean_change_s)}</dd>
        <dt>Най-засегната група</dt>
        <dd>
          {f.worst_group_change_s === null ? '—' : seconds(f.worst_group_change_s)}
          {f.worst_group && <span className="finalist-group">{groupLabel(f.worst_group)}</span>}
        </dd>
        <dt>Промени</dt>
        <dd>{f.changes}</dd>
      </dl>
      <p className="finalist-text">
        По-бързо от B в {f.faster_in_runs} от {f.compared_runs} сдвоени пускания (еднакъв трафик и seed).
        {allFaster ? '' : ' Разликата е в рамките на случайните колебания между пусканията.'}
      </p>
      {items.some((i) => !i.changes_routes) && (
        <p className="run-note">Маршрутите не се променят от тази намеса, затова ефектът ѝ може да е подценен.</p>
      )}
      {!f.confirmed && (
        <p className="run-error">Отпадна при повторните пускания: {whyNever(data, f.name).join('; ')}</p>
      )}
      <button type="button" className="finalist-show" onClick={() => onShow(f.name)}>
        Покажи на картата
      </button>
    </article>
  )
}
