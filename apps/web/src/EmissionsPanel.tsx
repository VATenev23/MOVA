import type { ScenarioResult } from './comparison'
import Panel from './Panel'

type Props = {
  result: ScenarioResult
  base: ScenarioResult | undefined
}

const kg = (v: number) => v.toLocaleString('bg-BG', { maximumFractionDigits: 1 })
const MINUS = '−'

// CO₂ and fuel for the whole simulated hour (Valeri's #90): SUMO's HBEFA estimate
// for its default petrol car, never a measurement. Shown only when the run has it.
export default function EmissionsPanel({ result, base }: Props) {
  const mine = result.emissions
  if (!mine) return null
  const theirs = base?.emissions
  const change = theirs ? mine.co2_kg - theirs.co2_kg : null
  const pct = theirs && theirs.co2_kg > 0 && change !== null ? (change / theirs.co2_kg) * 100 : null
  const signed = (v: number, unit: string) =>
    `${v > 0 ? '+' : v < 0 ? MINUS : ''}${kg(Math.abs(v))} ${unit}`
  return (
    <Panel
      title="CO₂ и гориво"
      aside={change !== null && base ? `${signed(change, 'кг')} спрямо ${base.key}` : undefined}
      className="emissions"
    >
      <div className="emissions-main">
        <span className="emissions-value">{kg(mine.co2_kg)}</span>
        <span className="emissions-unit">кг CO₂ за часа</span>
      </div>
      <dl className="emissions-list">
        <dt>Гориво</dt>
        <dd>{kg(mine.fuel_l)} л</dd>
        <dt>Изминати км</dt>
        <dd>{kg(mine.vehicle_km)} км</dd>
        {pct !== null && base && (
          <>
            <dt>CO₂ спрямо {base.key}</dt>
            <dd className={change! > 0 ? 'worse' : change! < 0 ? 'better' : ''}>
              {`${pct > 0 ? '+' : pct < 0 ? MINUS : ''}${Math.abs(pct).toLocaleString('bg-BG', { maximumFractionDigits: 1 })} %`}
            </dd>
          </>
        )}
      </dl>
      {(mine.is_lower_bound || theirs?.is_lower_bound) && (
        <p className="run-note">
          Някои пътувания не завършиха, затова емисиите им са преброени само отчасти. По-малко число тук не значи по-чисто.
        </p>
      )}
      <p className="emissions-source">Оценка на SUMO (HBEFA, бензинова кола Euro 4), не измерване.</p>
    </Panel>
  )
}
