import { DATA_LEVEL_LABELS, DATA_LEVEL_NOTES, type ComparisonData } from './comparison'
// What the simulation side recorded about the region: the closure, the assumed
// demand and why. Read at build time, so the panel never says more than the file.
import REGION from '../../../data/regions/meden-rudnik/region.json'

type Props = {
  data: ComparisonData
}

const number = (value: number, digits = 0) =>
  value.toLocaleString('bg-BG', { minimumFractionDigits: digits, maximumFractionDigits: digits })
const minutes = (seconds: number) => `${number(seconds / 60)} мин`

// "Данни и допускания" (brief §5, §10.4): the map's source, where the traffic
// comes from, the time window, the software and the limits, folded by default
// so it doesn't get in the way of the main task.
export default function DataPanel({ data }: Props) {
  const { demand, closure } = REGION
  const span = data.simulation_window
  const created = new Date(data.source.created_at)
  const transit = data.scenarios[0]?.transit // the same in every scenario, or absent in all
  return (
    <details className="panel data-panel">
      <summary className="panel-head">
        <h2 className="panel-title">Данни и допускания</h2>
        <span className="panel-aside">отвори</span>
      </summary>
      <div className="panel-body">
        <dl className="data-list">
          <dt>Ниво на данните</dt>
          <dd>
            {DATA_LEVEL_LABELS[data.data_level]}. {DATA_LEVEL_NOTES[data.data_level]}
          </dd>

          <dt>Карта</dt>
          <dd>
            OpenStreetMap, превърната в мрежа за SUMO. Изрязан е по-голям район от изследвания, за да влезе и
            трафикът, който минава през него.
          </dd>

          <dt>Затваряне</dt>
          <dd>
            {closure.street} между {closure.between.join(' и ')}, {number(closure.length_m)} м, {closure.lanes} ленти,
            еднопосочна към {closure.between[1]}.
          </dd>

          <dt>Трафик (допуснат, не е измерен)</dt>
          <dd>
            Всеки дом в по-широкия район прави средно {number(demand.car_trips_per_home_per_hour, 1)} пътувания с кола на час
            към центъра на Бургас. Колите тръгват през първите {minutes(demand.depart_end_s - demand.depart_begin_s)}.
            Това е най-високото пробвано ниво, при което A минава без телепортирания. Ще се замени с преброяване
            на място.
          </dd>

          {transit && (
            <>
              <dt>Градски транспорт</dt>
              <dd>
                Линии {[...new Set(transit.lines.map((l) => l.line))].join(' и ')} по {transit.source.label}.{' '}
                {transit.source.attribution}. Допуснато: {transit.source.dwell_s} сек на спирка и{' '}
                {transit.source.clock_at_model_zero} = начало на модела. Разписанието е план, не наблюдавани автобуси.
                Автобусите заемат място по улиците, затова пускане с автобуси се сравнява само с пускане с автобуси.
              </dd>
            </>
          )}

          <dt>Изчисление</dt>
          <dd>
            Симулирано време {minutes(span.end_s - span.begin_s)}. {data.source.engine_version}.
            {data.source.application_revision ? ` Версия на приложението ${data.source.application_revision.slice(0, 7)}.` : ''}{' '}
            Изчислено на {created.toLocaleString('bg-BG', { dateStyle: 'short', timeStyle: 'short' })}.
            Всички сценарии са с едно и също търсене и едни и същи входни файлове.
          </dd>

          <dt>Ограничения</dt>
          <dd>
            Маршрутите се избират преди пускането, затова ефектът от светофар или предимство може да е подценен.
            Точните минути на сутрешния пик още не са избрани. Числата са оценка на модел, не прогноза.
          </dd>
        </dl>
      </div>
    </details>
  )
}
