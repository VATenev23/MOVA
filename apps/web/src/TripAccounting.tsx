import type { GroupMetrics } from './comparison'

// Every expected trip ends in exactly one status, and the parts add up to the
// whole (AGENTS.md, data honesty rules). The bar makes that visible.
const STATUSES = [
  { field: 'arrived', label: 'пристигнали', className: 'st-arrived' },
  { field: 'running', label: 'още в движение', className: 'st-running' },
  { field: 'not_departed', label: 'не тръгнали', className: 'st-not-departed' },
  { field: 'unroutable', label: 'без маршрут', className: 'st-unroutable' },
  { field: 'missing', label: 'липсва запис', className: 'st-missing' },
] as const

export default function TripAccounting({ metrics }: { metrics: GroupMetrics }) {
  const present = STATUSES.filter((s) => metrics[s.field] > 0)
  const counted = STATUSES.reduce((sum, s) => sum + metrics[s.field], 0)

  return (
    <div className="glass dock-card accounting">
      <span className="dock-label">
        Отчетени {counted} от {metrics.expected} пътувания
      </span>
      <div className="accounting-bar" aria-hidden="true">
        {present.map((s) => (
          <span
            key={s.field}
            className={s.className}
            style={{ flexGrow: metrics[s.field] }}
          />
        ))}
      </div>
      <ul className="accounting-list">
        {present.map((s) => (
          <li key={s.field}>
            <span className={`dot ${s.className}`} aria-hidden="true" />
            {metrics[s.field]} {s.label}
          </li>
        ))}
      </ul>
    </div>
  )
}
