import { MEDEN_RUDNIK } from './region'

// Every colour on the map has a text equivalent here (brief §10.6).
const ITEMS = [
  { className: 'key-slower', label: 'по-бавно' },
  { className: 'key-faster', label: 'по-бързо' },
  { className: 'key-closed', label: 'затворено' },
  { className: 'key-no-data', label: 'няма данни' },
  { className: 'key-area', label: `изследван район (${MEDEN_RUDNIK.studyAreaStatus})` },
]

export default function Legend() {
  return (
    <ul className="float-card legend" aria-label="Легенда">
      {ITEMS.map((item) => (
        <li key={item.label}>
          <span className={`key ${item.className}`} aria-hidden="true" />
          {item.label}
        </li>
      ))}
    </ul>
  )
}
