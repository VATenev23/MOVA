<div align="center">
  <img src="apps/web/public/logo.png" width="120" alt="Логото на MOVA">

  <h1>MOVA</h1>

  <p><b>Промени улицата на екрана. Виж последствията за квартала.<br>Намери по-добър вариант, преди да се промени реалният град.</b></p>

  <p>
    <a href="https://github.com/VATenev23/MOVA/actions/workflows/tests.yml"><img alt="Проверки" src="https://github.com/VATenev23/MOVA/actions/workflows/tests.yml/badge.svg"></a>
    <img alt="SUMO 1.28" src="https://img.shields.io/badge/SUMO-1.28-50689a">
    <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-50689a">
    <img alt="React 19" src="https://img.shields.io/badge/React-19-50689a">
    <img alt="PostgreSQL 17" src="https://img.shields.io/badge/PostgreSQL-17-50689a">
    <a href="LICENSE"><img alt="GNU GPL v3" src="https://img.shields.io/badge/license-GPL--3.0-50689a"></a>
  </p>

  <p>
    <a href="https://codingburgas-my.sharepoint.com/:w:/r/personal/ihnoneva24_codingburgas_bg/_layouts/15/Doc.aspx?sourcedoc=%7B1A68BADA-7AC3-4BA3-8EA2-617B19C84241%7D&file=MOVA-documentation.docx&action=default&mobileredirect=true"><img alt="Документация на проекта" src="https://img.shields.io/badge/%D0%94%D0%BE%D0%BA%D1%83%D0%BC%D0%B5%D0%BD%D1%82%D0%B0%D1%86%D0%B8%D1%8F-Word-17233a?style=for-the-badge"></a>
    <a href="https://mova-app.tech"><img alt="Сайтът онлайн" src="https://img.shields.io/badge/%D0%A1%D0%B0%D0%B9%D1%82-mova--app.tech-d9620b?style=for-the-badge"></a>
  </p>
</div>

<div align="center">
  <img src="docs/readme/closure.svg" width="100%" alt="Колите минават по Петрова нива. Улицата се затваря и колите тръгват по обходните улици.">
</div>

---

## За проекта

**MOVA** (*move* + *vision*) е уеб приложение, което показва какво ще стане с движението, ако се затвори улица. Работи върху истинската карта на квартал: първият е **ж.к. Меден рудник, Бургас**, а казусът е затварянето на **ул. Петрова нива**.

Симулациите се пускат със [SUMO](https://eclipse.dev/sumo/) от отделни **работници** на различни компютри. Сайтът само ги поръчва и показва резултата.

Проект за Националния есенен турнир по ИТ „Джон Атанасов“ 2026, направление **„Разпределени приложения“**.

> [!IMPORTANT]
> **Ниво на данните: работен модел.** Картата е истинска (OpenStreetMap), но трафикът е **допуснат, не е измерен**. Резултатите са условни сценарии за обсъждане, не прогноза. Сайтът го пише на всеки екран.

## Документация

> [!TIP]
> **[Документацията на MOVA за турнира (Word)](https://codingburgas-my.sharepoint.com/:w:/r/personal/ihnoneva24_codingburgas_bg/_layouts/15/Doc.aspx?sourcedoc=%7B1A68BADA-7AC3-4BA3-8EA2-617B19C84241%7D&file=MOVA-documentation.docx&action=default&mobileredirect=true)**
>
> Официалната документация по регламента на турнира „Джон Атанасов“: тема, автори, ръководител, цели, етапи на разработка, сложност, описание на функционалностите и техническа реализация. С картинки от приложението и измерванията на работниците.

## A, B и C

<div align="center">
  <img src="docs/readme/abc.svg" width="100%" alt="Три сценария с еднакво търсене: A преди, B затворено, C затваряне плюс малка мярка.">
</div>

| Сценарий | Какво е | Сравнява се с |
| :---: | :--- | :--- |
| **A** | Преди: улицата е отворена | — |
| **B** | Затворено: само затварянето | A |
| **C** | Вариант: затварянето плюс мярка от каталога (светофар, предимство, забрана за завой, 30 км/ч) или разрешена двойка | B |

И трите сценария са с **едно и също търсене на пътувания**, затова разликата идва само от промяната. Всяко очаквано пътуване се отчита като пристигнало, още в движение, нетръгнало или без маршрут. Ако броят не се събира, сайтът показва грешка вместо числа.

<details>
<summary><b>Как се чете екранът</b></summary>

<br>

- **Цвят на улицата:** колко коли повече (кехлибарено) или по-малко (синьо) минават спрямо A.
- **Дебелина:** колко коли минават в избрания сценарий.
- **Червено-бяла бариера:** затворената улица.
- **Кой губи и кой печели:** групите пътувания (откъде → накъде), подредени по промяната на средното време.
- **Проверка за качество:** телепортирания, незавършени пътувания и пътувания без маршрут. Сценарий, който не я минава, никога не се препоръчва.
- **Данни и допускания:** откъде е картата, как е допуснат трафикът, версията на SUMO, ограниченията.

</details>

<div align="center">
  <img src="docs/readme/app.jpg" width="100%" alt="Екранът на MOVA: картата на Меден рудник със затворената Петрова нива, показателите и панелите за пускане и търсене.">
</div>

## Намери варианти

<div align="center">
  <img src="docs/readme/search.svg" width="100%" alt="Търсенето пробва 9 мерки и двойки при три нива на трафика и стига до честен извод.">
</div>

„Намери варианти“ пробва всички мерки и разрешени двойки от каталога при трафик **0,8 / 1,0 / 1,2** от допуснатия.

1. **Етап 1:** A, B и всеки кандидат при всяко ниво: 33 пускания за Меден рудник.
2. **Присъда за всеки кандидат:**
   - кандидат с телепортирания, незавършени пътувания или откъснат квартал **никога** не се препоръчва;
   - кандидат, който не е по-добър от само затварянето, отпада;
   - при ниво, на което дори B не минава проверката, моделът е **извън обхвата си** и това ниво не съди никого.
3. **Етап 2:** до три финалиста се пускат отново с нови seed-ове. Картата на всеки казва в колко сдвоени пускания е бил по-бърз от B.

Резултатът за Петрова нива (мрежата със светофара, 18.11.2026): **нито една мярка не е по-добра от само затварянето.** MOVA го казва честно, вместо да измисли победител.

## Разпределено приложение

<div align="center">
  <img src="docs/readme/workers.svg" width="100%" alt="Работник спира по средата на задача. След 45 секунди задачата се връща в опашката и друг работник я довършва.">
</div>

| Част | Какво прави |
| :--- | :--- |
| **Сайт** (`apps/web`) | React и MapLibre. „Пусни“ връща веднага (HTTP 202), после пита за напредъка |
| **API** (`apps/api`) | FastAPI и PostgreSQL. Вход, сценарии, опашка от задачи, сравнения, търсене, споделени линкове |
| **Работник** (`apps/worker`) | Взема задача, проверява SHA-256 на входните файлове, пуска SUMO, качва резултата |
| **Симулация** (`packages/simulation`) | Мрежата от OSM, мерките, показателите, правилата на търсенето |
| **Договор** (`packages/contracts`) | JSON схемите на резултатите, които сайтът и API-то проверяват |

- Задачата се взема с `SELECT … FOR UPDATE SKIP LOCKED`, затова двама работници никога не вземат една и съща задача.
- Работникът потвърждава на всеки 10 сек, че е жив. Ако мълчи 45 сек, задачата се връща в опашката и друг работник я довършва.
- Закъснял резултат от стар опит се отказва, затова всеки резултат се приема **точно веднъж**. След 3 изгубени опита задачата е неуспешна.
- Различни входни файлове, версия на SUMO или seed означават, че няма сравнение.

**Измерено** (19.11.2026, едно и също търсене от 33 задачи, [`docs/validation/measurements.md`](docs/validation/measurements.md)):

| | Резултат |
| :--- | :--- |
| 2 работника | **1,89 пъти** по-бързо от един |
| 4 работника | **3,42 пъти** по-бързо от един |
| Работник, спрян по средата на задача | задачата се довършва от друг след **45,75 сек**, приета точно веднъж, със същия резултат |

## Стартиране локално

Нужни са **Docker Desktop**, **Node.js 24** и **Python 3.12**. Командите са за Windows PowerShell от главната папка.

1. Базата и API-то:

   ```powershell
   docker compose up -d --build
   docker compose exec api python -m mova_api.users add planner@mova.test --role planner
   ```

2. Мрежата на Меден рудник и районът в базата:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -e "packages/simulation[dev]" -e apps/worker eclipse-sumo==1.28.0
   .venv\Scripts\python -m simulation.region data/regions/meden-rudnik
   docker compose exec api python -m mova_api.regions add /data/regions/meden-rudnik
   ```

   Първото пускане сваля данните от OpenStreetMap **такива, каквито са били на 5.11.2026** (чрез Overpass, `snapshot` в `region.json`). Така всеки компютър получава същата карта и същите числа като в документацията ([#97](https://github.com/VATenev23/MOVA/issues/97)). Ако Overpass е зает, командата изчаква и опитва пак.

3. Работник (може и на друг компютър):

   ```powershell
   docker compose exec api python -m mova_api.workers add my-laptop     # показва ключа само веднъж
   $env:MOVA_WORKER_TOKEN = "..."
   .venv\Scripts\python -m mova_worker --api http://127.0.0.1:8000
   ```

4. Сайтът:

   ```powershell
   cd apps/web
   npm install
   npm run dev          # http://localhost:5173
   ```

Подробности за всяка част: [`apps/web`](apps/web/README.md), [`apps/api`](apps/api/README.md), [`apps/worker`](apps/worker/README.md), [`data/regions/meden-rudnik`](data/regions/meden-rudnik/README.md).

> [!NOTE]
> Папка с кирилица в пътя работи. SUMO може да покаже „SUMO_HOME is not set properly, disabling XML validation“. Предупреждението е безобидно: изключва се само проверката на XML схемите.

## Онлайн версия

Сайтът работи на **https://mova-app.tech**. Тестов акаунт получавате от отбора.

[`deploy/`](deploy/README.md) пуска сайта, API-то и базата на един Linux сървър. Има HTTPS сертификат от Let's Encrypt, тестови акаунти за всяка роля и нощно резервно копие. Инструкцията е от празен сървър до проверката от друг компютър.

## Проверки

| Проверка | Какво покрива |
| :--- | :--- |
| **GitHub Actions** при всеки PR | симулацията със SUMO; API-то и работникът с истински PostgreSQL; build и lint на сайта |
| **Тестове на API-то** | вход и CSRF, достъп, опашка (8 работника, 20 задачи, без дублиране), възстановяване при паднал работник, сравнение, търсене, споделяне |
| **Playwright** (`apps/web/e2e`) | целият поток в браузъра: вход → мярка → истински SUMO → сравнение → линк без вход → спиране |

```powershell
$env:REQUIRE_SUMO = "1"; $env:REQUIRE_DB = "1"
$env:TEST_DATABASE_URL = "postgresql+psycopg://mova:mova-local-dev@127.0.0.1:5432/mova_test"
.venv\Scripts\python -m pytest                      # симулацията
cd apps/api; ..\..\.venv\Scripts\python -m pytest   # API-то
```

С `REQUIRE_SUMO` и `REQUIRE_DB` тестовете падат, вместо тихо да се пропуснат, ако липсва SUMO или база.

## Всички документи

| Документ | Какво има |
| :--- | :--- |
| **[Документация за турнира (Word)](https://codingburgas-my.sharepoint.com/:w:/r/personal/ihnoneva24_codingburgas_bg/_layouts/15/Doc.aspx?sourcedoc=%7B1A68BADA-7AC3-4BA3-8EA2-617B19C84241%7D&file=MOVA-documentation.docx&action=default&mobileredirect=true)** | Официалната документация на проекта по регламента |
| [`PROJECT_BRIEF.md`](PROJECT_BRIEF.md) | Пълното задание |
| [`docs/PLAN.md`](docs/PLAN.md) | Седмиците, изходите и кой какво прави |
| [`docs/decisions/`](docs/decisions/) | Важните решения: реална мрежа и допуснато търсене, каталог на мерките, „Намери варианти“ |
| [`docs/pitch/`](docs/pitch/index.html) | Презентацията за журито (HTML, работи и без интернет). Отваря се в Chrome или Edge, F е цял екран, стрелките сменят стъпките, N показва бележките |
| [`docs/competition/`](docs/competition/) | Черновата на документацията, диплянката и сценарият на демото |

## Екип

<table>
<tr>
<td align="center" width="50%">
<img src="https://github.com/IHNoneva24.png?size=160" width="96" alt=""><br>
<a href="https://github.com/IHNoneva24"><b>Ивета Нонева</b></a><br>
<sub>Продукт, интерфейс и API</sub><br>
<sub><code>apps/web</code> · <code>apps/api</code> · <code>deploy</code></sub>
</td>
<td align="center" width="50%">
<img src="https://github.com/VATenev23.png?size=160" width="96" alt=""><br>
<a href="https://github.com/VATenev23"><b>Валери Тенев</b></a><br>
<sub>Симулация, данни и работници</sub><br>
<sub><code>packages/simulation</code> · <code>apps/worker</code> · <code>data</code></sub>
</td>
</tr>
</table>

Всяка промяна минава през pull request, който **другият** преглежда. Никой не пише директно в `main`.

## Лиценз

[GNU GPL v3.0](LICENSE). Използваните библиотеки и данни и лицензите им са в [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Картографски данни © участниците в [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL. Подложката на картата е от [OpenFreeMap](https://openfreemap.org/) и OpenMapTiles.
