import { SCENARIOS, type ScenarioKey } from './scenarios'

type Props = {
  selected: ScenarioKey
  onSelect: (key: ScenarioKey) => void
}

// A / B / C as road lanes, separated by dashed lane markings like the logo's road.
export default function ScenarioSwitch({ selected, onSelect }: Props) {
  return (
    <div className="lanes" role="group" aria-label="Сценарий">
      {SCENARIOS.map(({ key, label }) => (
        <button
          key={key}
          type="button"
          className="lane"
          aria-pressed={key === selected}
          onClick={() => onSelect(key)}
        >
          <span className="lane-key">{key}</span> {label}
        </button>
      ))}
    </div>
  )
}
