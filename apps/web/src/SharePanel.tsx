import { useState } from 'react'
import type { ComparisonData } from './comparison'
import { downloadCsv, downloadJson } from './exportResults'
import Panel from './Panel'
import { revokeShares, shareRun, type ShareLink } from './runs'

type Props = {
  data: ComparisonData
  // The run on screen, when it can be shared: only a run of your own, never the example file.
  runId?: string
}

const dateTime = (iso: string) => new Date(iso).toLocaleString('bg-BG', { dateStyle: 'short', timeStyle: 'short' })

// Share a run as a read-only link, and take the numbers away as JSON, CSV or print (brief §10.5).
export default function SharePanel({ data, runId }: Props) {
  const [link, setLink] = useState<ShareLink | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const url = link ? `${window.location.origin}${link.path}` : ''

  async function act(work: () => Promise<void>) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await work()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const create = () => act(async () => setLink(await shareRun(runId!)))

  const copy = () =>
    act(async () => {
      await navigator.clipboard.writeText(url)
      setMessage('Линкът е копиран.')
    })

  const revoke = () =>
    act(async () => {
      await revokeShares(runId!)
      setLink(null)
      setMessage('Всички линкове към това пускане вече не работят.')
    })

  return (
    <Panel title="Сподели и изтегли" className="share">
      {runId && !link && (
        <button type="button" className="share-button" onClick={create} disabled={busy}>
          Създай линк само за четене
        </button>
      )}
      {link && (
        <>
          <label className="share-field">
            Линк
            <input type="text" readOnly value={url} onFocus={(e) => e.currentTarget.select()} />
          </label>
          <div className="share-actions">
            <button type="button" onClick={copy} disabled={busy}>Копирай</button>
            <button type="button" onClick={revoke} disabled={busy}>Спри линковете</button>
          </div>
          <p className="share-note">
            Който има линка, вижда това сравнение без вход, но не може да променя нищо. Важи до {dateTime(link.expires_at)}.
          </p>
        </>
      )}
      <div className="share-actions">
        <button type="button" onClick={() => downloadJson(data)}>JSON</button>
        <button type="button" onClick={() => downloadCsv(data)}>CSV</button>
        <button type="button" onClick={() => window.print()}>Печат</button>
      </div>
      {message && <p className="share-note" role="status">{message}</p>}
      {error && <p className="run-error" role="alert">{error}</p>}
    </Panel>
  )
}
