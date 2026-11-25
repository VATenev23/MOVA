import type { ScenarioResult } from './comparison'
import Panel from './Panel'

type Props = {
  result: ScenarioResult
  base: ScenarioResult | undefined
}

const W = 292
const H = 150
const PAD = { top: 14, right: 6, bottom: 34, left: 6 }

// "How long trips take depending on when you leave" (Valeri's #89/#90): the
// morning in 10-minute steps, the selected scenario next to its base. A step
// with no arrivals has no bar: null is not 0.
export default function TimeProfilePanel({ result, base }: Props) {
  const mine = result.time_profile
  if (!mine?.length) return null
  const theirs = base?.time_profile
  const values = [...mine, ...(theirs ?? [])].map((s) => s.mean_time_s ?? 0)
  const top = Math.max(...values, 1)
  const slot = (W - PAD.left - PAD.right) / mine.length
  const bar = theirs ? slot * 0.34 : slot * 0.5
  const height = (v: number) => ((H - PAD.top - PAD.bottom) * v) / top
  const y = (v: number) => H - PAD.bottom - height(v)
  const minutes = (s: number) => Math.round(s / 60)
  const sec = (v: number | null) => (v === null ? '—' : `${Math.round(v)}`)

  return (
    <Panel title="Сутринта по 10 минути" aside="средно време, сек" className="time-profile">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img"
        aria-label={`Средно време за пътуване според кога тръгват колите, сценарий ${result.key}${base ? ` и ${base.key}` : ''}`}>
        {mine.map((step, i) => {
          const x = PAD.left + i * slot + slot / 2
          const other = theirs?.[i]
          return (
            <g key={step.begin_s}>
              {other && other.mean_time_s !== null && (
                <g>
                  <rect x={x - bar - 1} y={y(other.mean_time_s)} width={bar} height={height(other.mean_time_s)} rx="2" className="tp-base" />
                  <text x={x - bar / 2 - 1} y={y(other.mean_time_s) - 3} className="tp-value" textAnchor="middle">{sec(other.mean_time_s)}</text>
                </g>
              )}
              {step.mean_time_s !== null && (
                <g>
                  <rect x={theirs ? x + 1 : x - bar / 2} y={y(step.mean_time_s)} width={bar} height={height(step.mean_time_s)} rx="2" className="tp-mine" />
                  <text x={theirs ? x + 1 + bar / 2 : x} y={y(step.mean_time_s) - 3} className="tp-value tp-value-mine" textAnchor="middle">{sec(step.mean_time_s)}</text>
                </g>
              )}
              <text x={x} y={H - PAD.bottom + 14} className="tp-axis" textAnchor="middle">
                {minutes(step.begin_s)}–{minutes(step.end_s)}
              </text>
              <text x={x} y={H - PAD.bottom + 27} className="tp-count" textAnchor="middle">{step.departing} коли</text>
            </g>
          )
        })}
        <line x1={PAD.left} x2={W - PAD.right} y1={H - PAD.bottom} y2={H - PAD.bottom} className="tp-axis-line" />
      </svg>
      <p className="tp-legend">
        {base && theirs && <span><span className="tp-key tp-base" aria-hidden="true" /> {base.key}</span>}
        <span><span className="tp-key tp-mine" aria-hidden="true" /> {result.key}</span>
        <span className="tp-note">минути от началото на сутринта, по кога колите искат да тръгнат</span>
      </p>
    </Panel>
  )
}
