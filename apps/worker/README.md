# apps/worker — работник на MOVA

Работникът взема задачи от API-то, пуска SUMO и връща резултата (заданието, §12). Говори само с API-то по HTTP(S), никога направо с базата, затова може да работи и на друг компютър (#24).

За всяка задача:
1. `POST /internal/worker/claim`: взема най-старата чакаща задача.
2. Изтегля входните файлове (мрежа, пътувания, каталог на намесите) и проверява SHA-256 на всеки. При разминаване задачата пропада с `input_hash_mismatch` и не се изпълнява.
3. Пуска същия код като командния ред (`simulation.pipeline.run_scenario`): `netconvert`, `duarouter`, `sumo` като подпроцеси, без shell. Докато върви, на всеки 10 s праща heartbeat.
4. Качва резултатните файлове (`trips.csv`, `tripinfo.xml`, `tools.log`…) с техните хешове и чак след това праща окончателния резултат. API-то го приема само ако всеки файл е качен с точно този хеш.
5. При грешка праща `fail` с код (`invalid_scenario`, `intervention_error`, `netconvert_exit_1`, `worker_error`…) и изхода на инструмента. Нищо не се скрива.

Ако API-то каже, че опитът вече не е текущ (изтекъл срок, отменена задача), работникът спира и не докладва нищо. Ако API-то не отговаря, работникът продължава да пита. Срокът на задачата изтича и тя минава към друг работник (#23). Временните грешки (напр. пълен диск, `worker_io_error`) се докладват като `retryable` и задачата се пробва отново.

## Инсталиране

От главната папка на проекта, в същата виртуална среда:

```powershell
.venv\Scripts\python -m pip install eclipse-sumo==1.28.0 -e packages/simulation -e apps/worker
```

## Стартиране

Токенът се създава на машината с API-то (`python -m mova_api.workers add <име>`) и се подава **само през средата**, не в командния ред:

```powershell
$env:MOVA_WORKER_TOKEN = "..."
.venv\Scripts\python -m mova_worker --api http://127.0.0.1:8000                 # работи, докато не го спреш (Ctrl+C)
.venv\Scripts\python -m mova_worker --api http://127.0.0.1:8000 --until-empty   # спира, когато няма задачи
```

`--work-dir` (по подразбиране `worker-data/`) пази изтеглените входове по хеш и папка за всеки опит.

## Параметри на задачата

Задачата казва само какво да се пусне: хешове на файлове, id на ребра и кодове от каталога. Никога команда, път или URL.

```json
{
  "region": "meden-rudnik",
  "scenario": {"key": "C", "label": "Петрова нива closed + C2", "closed_edges": ["332219043"], "interventions": ["C2"]},
  "settings": {"end_s": 3600, "seed": 42},
  "inputs": [
    {"role": "net", "name": "base.net.xml", "sha256": "…"},
    {"role": "trips", "name": "trips.xml", "sha256": "…"},
    {"role": "catalog", "name": "interventions.json", "sha256": "…"}
  ]
}
```

Резултатът (`result` на задачата) съдържа сценария във формата на договора за сравнение (`groups`, `quality`, `interventions`), числата по улици (`edges`), таблицата на намесите, хешовете на входовете, версията на SUMO, seed-овете и списъка с качените файлове.

## Тестове

Нужни са PostgreSQL (`TEST_DATABASE_URL`, както за `apps/api`), SUMO и инсталирано API (`pip install -e "apps/api[dev]"`). Тестовете пускат истинското API с uvicorn на свободен порт и работника срещу него.

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://mova:mova-local-dev@127.0.0.1:5432/mova_test"
$env:REQUIRE_DB = "1"; $env:REQUIRE_SUMO = "1"
..\..\.venv\Scripts\python -m pytest     # от папката apps/worker
```

`test_meden_rudnik.py` пуска A, B и C за Меден рудник през API-то и работника и проверява, че A и B съвпадат число по число с `data/regions/meden-rudnik/fixtures/comparison.v1.json`. Нужна е мрежата от `python -m simulation.region`, затова в CI се пропуска.

## Още не

- Спиране на SUMO насред изпълнение при отмяна: сега работникът спира след текущия инструмент и не докладва. Изпълненията са около 1 s, затова не е спешно.
- HTTPS и втори компютър: #24.
