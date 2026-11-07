import { SCENARIOS, type ScenarioKey } from './scenarios'

type Props = {
  selected: ScenarioKey
  onSelect: (key: ScenarioKey) => void
}

// A / B / C as tabs in the middle of the top bar.
export default function ScenarioSwitch({ selected, onSelect }: Props) {
  return (
    <nav className="tabs" aria-label="Сценарий">
      {SCENARIOS.map(({ key, label }) => (
        <button
          key={key}
          type="button"
          className="tab"
          aria-pressed={key === selected}
          onClick={() => onSelect(key)}
        >
          <span className="tab-key">{key}</span> {label}
        </button>
      ))}
    </nav>
  )
}
