import Panel from './Panel'
import { MAP_COLORS } from './streetColors'
import { MEDEN_RUDNIK } from './region'
import type { ScenarioKey } from './scenarios'

type Props = {
  scenario: ScenarioKey
  maxChange: number // largest change in cars on one street, from the data
  hasStreetData: boolean // false when this scenario has no per-street results
}

const MINUS = '−'

// Every colour on the map has a text equivalent here (brief §10.6).
export default function Legend({ scenario, maxChange, hasStreetData }: Props) {
  const showsChange = scenario !== 'A' && maxChange > 0
  return (
    <Panel title="Легенда" className="legend">
      {!hasStreetData ? (
        <span className="legend-item">Няма данни по улици за сценарий {scenario}.</span>
      ) : showsChange ? (
        <div className="legend-scale">
          <span className="legend-caption">Коли спрямо A</span>
          <span
            className="legend-ramp"
            aria-hidden="true"
            style={{ background: `linear-gradient(90deg, ${MAP_COLORS.fewer}, ${MAP_COLORS.same}, ${MAP_COLORS.more})` }}
          />
          <span className="legend-ticks">
            <span>{MINUS}{maxChange} по-малко</span>
            <span>0</span>
            <span>+{maxChange} повече</span>
          </span>
        </div>
      ) : (
        <span className="legend-item">
          <span className="key" style={{ borderTop: `4px solid ${MAP_COLORS.volume}` }} aria-hidden="true" />
          коли по улицата
        </span>
      )}
      <ul>
        <li className="legend-item">
          <span className="key key-width" aria-hidden="true" />
          по-дебело = повече коли
        </li>
        <li className="legend-item">
          <span className="key" style={{ borderTop: `4px solid ${MAP_COLORS.noData}` }} aria-hidden="true" />
          няма коли
        </li>
        {scenario !== 'A' && (
          <li className="legend-item">
            <span className="key key-closed" aria-hidden="true" />
            затворено
          </li>
        )}
        <li className="legend-item">
          <span className="key key-area" aria-hidden="true" />
          изследван район ({MEDEN_RUDNIK.studyAreaStatus})
        </li>
      </ul>
    </Panel>
  )
}
