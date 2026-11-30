import { SCENARIOS, type ScenarioKey } from './scenarios'

type Props = {
  selected: ScenarioKey
  onSelect: (key: ScenarioKey) => void
  // Scenarios the shown result has. A run without a measure has only A and B.
  available: ScenarioKey[]
}

const MISSING: Partial<Record<ScenarioKey, string>> = {
  C: 'В този резултат няма вариант C. Избери мярка в „Пусни“ или пусни „Намери варианти“.',
}

// A / B / C as tabs in the middle of the top bar.
export default function ScenarioSwitch({ selected, onSelect, available }: Props) {
  return (
    <nav className="tabs" aria-label="Сценарий">
      {SCENARIOS.map(({ key, label }) => {
        const missing = !available.includes(key)
        return (
          <button
            key={key}
            type="button"
            className="tab"
            aria-pressed={key === selected}
            disabled={missing}
            title={missing ? (MISSING[key] ?? `В този резултат няма сценарий ${key}.`) : undefined}
            onClick={() => onSelect(key)}
          >
            <span className="tab-key">{key}</span> {label}
          </button>
        )
      })}
    </nav>
  )
}
