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

## Втори компютър в същата мрежа (#24)

Целта на #24: задачите на едно пускане се делят между два компютъра. Тук API-то е на компютър **А** (Валери, macOS), а втори работник е на компютър **Б** (Ивета, Windows). Когато сайтът е онлайн, работникът се свързва към сървъра по HTTPS (`deploy/README.md`) и тази част не е нужна.

**Преди да започнете:** двата компютъра трябва да се виждат.
- Училищният Wi-Fi често не пуска устройствата да говорят помежду си.
- Най-сигурно е да вържете двата лаптопа към **хотспота на телефон**.
- Тук връзката е обикновен HTTP. Токените минават незащитени, затова го правете само в своя мрежа и спрете API-то след това.

### На компютър А (API-то)

1. Адресът на компютъра в мрежата:

   ```bash
   ipconfig getifaddr en0          # напр. 172.20.10.2
   ```

2. API-то, слушащо и в мрежата, не само на `127.0.0.1`. От `apps/api`, с `DATABASE_URL` и `STORAGE_DIR` като обикновено:

   ```bash
   ../../.venv/bin/uvicorn mova_api.main:app --host 0.0.0.0 --port 8000
   ```

3. Токен за втория работник. Дайте го на Ивета лично, никога в Git или в общ чат:

   ```bash
   ../../.venv/bin/python -m mova_api.workers add iveta-laptop
   ```

4. По желание и свой работник, както в „Стартиране“ по-горе.

### На компютър Б (работникът)

Нужни са само кодът, Python, SUMO и работникът. Не са нужни базата, API-то и сайтът. От главната папка, в PowerShell:

```powershell
git pull
.venv\Scripts\python -m pip install eclipse-sumo==1.28.0 -e packages/simulation -e apps/worker
curl.exe http://172.20.10.2:8000/api/health        # адресът от А; трябва да върне "status":"ok"
$env:MOVA_WORKER_TOKEN = "<токенът от А>"
.venv\Scripts\python -m mova_worker --api http://172.20.10.2:8000
```

- Ако `curl` не отговаря, компютрите не се виждат: вижте „Преди да започнете“.
- Ако работникът пише „refused the worker token (401)“, токенът е грешен или отменен. Спира сам.
- Компютър Б не приема връзки, той само пита А. Затова на Б не е нужно да се отваря нищо в защитната стена.

### Проверката (готово, когато задачите се делят)

1. В сайта, на компютър А, пуснете „Намери варианти“. Това са 33 задачи.
2. И двата прозореца с работници показват задачи.
3. Колко е взел всеки работник, на компютър А:

   ```bash
   psql -h 127.0.0.1 -U mova -d mova -c "SELECT w.name, count(*) FROM job_attempts a
     JOIN jobs j ON j.id = a.job_id JOIN workers w ON w.id = a.worker_id
     WHERE j.experiment_id = (SELECT id FROM experiments ORDER BY created_at DESC LIMIT 1)
     GROUP BY w.name"
   ```

   Паролата е тази от `.env` (локално по подразбиране `mova-local-dev`).

**За демонстрацията пред журито (§22):** по време на търсене затворете прозореца на работника на Б или изключете Wi-Fi-то му.
- Задачата, която е държал, се връща в опашката след срока (45 s) и работникът на А я довършва.
- В `job_attempts` се вижда `lease_expired` за Б и `succeeded` за А.
- На една машина същото е измерено в `docs/validation/measurements.md`: 45,8 s от убиването до приетия резултат.

### След това

```bash
../../.venv/bin/python -m mova_api.workers revoke iveta-laptop
```

Спрете и API-то (Ctrl+C), за да не остане отворено в мрежата.

## Още не

- Спиране на SUMO насред изпълнение при отмяна: сега работникът спира след текущия инструмент и не докладва. Изпълненията са около 1 s, затова не е спешно.
- HTTPS между работника и API-то идва със сървъра (`deploy/README.md`). В локалната мрежа връзката е HTTP.
