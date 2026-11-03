# apps/web — MOVA

Уеб интерфейсът: React + TypeScript + Vite, карта с [MapLibre GL JS](https://maplibre.org/).

Показва картата на Меден рудник и екран за сравнение A/B/C. Засега числата идват от примерен файл: истински резултат от Stage 0, но върху изкуствена тестова мрежа, не върху Бургас. Затова сайтът го означава като „Синтетичен пример“.

## Стартиране

Нужен е Node.js 24 LTS. От папката `apps/web`:

```powershell
npm install
npm run dev      # http://localhost:5173
npm run build    # проверка на типовете + сглобяване в dist/
npm run lint
```

Отваряй сайта на `http://localhost:5173`, не `index.html` с двоен клик: тогава страницата остава празна.

## Затворената улица

`public/regions/meden-rudnik/closure.geojson` е отсечката на Петрова нива от решение D1 ([OSM way 332219043](https://www.openstreetmap.org/way/332219043), 346 м), свалена от OpenStreetMap API. Източникът, датата и лицензът (© участниците в OpenStreetMap, ODbL 1.0) са записани във файла. За да я свалиш наново, от главната папка на проекта:

```powershell
python apps/web/scripts/fetch_closure.py
```

## Примерни данни

`public/fixtures/stage0-two-routes.json` е направен от едно пускане на Stage 0, без промени в числата. За да го направиш наново, от главната папка на проекта:

```powershell
python -m simulation.stage0
python apps/web/scripts/make_stage0_fixture.py runs/stage0/<време на пускането>
```

Форматът е чернова, докато не се договори общият формат за сравнение (issue #6).

## Карта

Подложката е от [OpenFreeMap](https://openfreemap.org/) (безплатна, без ключ). Данни © участниците в [OpenStreetMap](https://www.openstreetmap.org/copyright). Атрибуцията се показва долу вдясно на картата.
