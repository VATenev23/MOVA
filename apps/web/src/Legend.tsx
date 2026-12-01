import Panel from './Panel'
import { BUS_COLORS, MAP_COLORS, busLineColors } from './streetColors'
import type { TransitBlock } from './comparison'
import { MEDEN_RUDNIK } from './region'
import type { ScenarioKey } from './scenarios'

type Props = {
  scenario: ScenarioKey
  maxChange: number // largest change in cars on one street, from the data
  hasStreetData: boolean // false when this scenario has no per-street results
  transit?: TransitBlock // buses of this scenario; absent when it has none
}

const MINUS = '−'

// Every colour on the map has a text equivalent here (brief §10.6).
export default function Legend({ scenario, maxChange, hasStreetData, transit }: Props) {
  const showsChange = scenario !== 'A' && maxChange > 0
  // Same colours as the map: one per line name, in the order busLineColors gives.
  const lineColors = transit ? busLineColors(transit.lines.map((l) => l.line)) : {}
  const hasMissedStops = transit?.lines.some((l) => l.stops.some((s) => !s.served)) ?? false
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
        {transit && (
          <>
            {Object.entries(lineColors).map(([line, color]) => (
              <li key={line} className="legend-item">
                <span className="key key-bus" style={{ borderTop: `3px dashed ${color}` }} aria-hidden="true" />
                автобус {line}
              </li>
            ))}
            <li className="legend-item">
              <span
                className="key-stop"
                style={{ background: BUS_COLORS.stop, borderColor: BUS_COLORS.stopEdge }}
                aria-hidden="true"
              />
              спирка
            </li>
            {hasMissedStops && (
              <li className="legend-item">
                <span
                  className="key-stop key-stop-missed"
                  style={{ background: BUS_COLORS.missed, borderColor: BUS_COLORS.stopEdge }}
                  aria-hidden="true"
                >
                  ×
                </span>
                пропусната спирка
              </li>
            )}
          </>
        )}
      </ul>
    </Panel>
  )
}
