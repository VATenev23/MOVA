# apps/api — MOVA API

FastAPI + PostgreSQL + SQLAlchemy + Alembic. Засега има:
- проверка на здравето `GET /api/health`;
- таблиците от заданието (§13.1): `users`, `regions`, `scenarios`, `experiments`, `jobs`, `workers`;
- опашката от задачи за работниците `/internal/...` (§12–13.3, #16);
- вход с акаунт: `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me` (§14).

Сценариите и експериментите идват в следващите PR-и.

## Стартиране с Docker (базата + API)

От главната папка на проекта. Трябва ти пуснат Docker Desktop.

```powershell
docker compose up -d --build
```

- API: http://127.0.0.1:8000/api/health → `{"status": "ok", "database": "ok"}`
- Документация на API-то: http://127.0.0.1:8000/docs
- PostgreSQL: `127.0.0.1:5432`, база `mova`, потребител `mova`

При всяко стартиране контейнерът на API-то първо пуска `alembic upgrade head`. Ако миграцията не мине, API-то не тръгва.

```powershell
docker compose logs api     # какво се е случило
docker compose down         # спира, данните остават
docker compose down -v      # спира и изтрива базата
```

Паролата по подразбиране е само за локална работа. Друга се задава в `.env` (виж `.env.example`), който никога не се качва в Git.

## Разработка без Docker за API-то

Базата пак е в Docker (`docker compose up -d db`). От папката `apps/api`:

```powershell
..\..\.venv\Scripts\python -m pip install -e ".[dev]"
..\..\.venv\Scripts\alembic upgrade head
..\..\.venv\Scripts\uvicorn mova_api.main:app --reload
```

Адресът на базата е `127.0.0.1`, не `localhost`. На Windows `localhost` първо опитва IPv6 и всяка връзка чака около минута.

## Тестове

```powershell
docker compose up -d db
docker compose exec db createdb -U mova mova_test      # веднъж: отделна база само за тестове
$env:TEST_DATABASE_URL = "postgresql+psycopg://mova:mova-local-dev@127.0.0.1:5432/mova_test"
$env:REQUIRE_DB = "1"                                   # без база тестовете падат, не се пропускат
..\..\.venv\Scripts\python -m pytest                    # от папката apps/api
```

Тестовете на миграциите изтриват и създават наново таблиците в `mova_test`, затова никога не ги насочвай към `mova`. Проверяват:
- че всички таблици се създават и изтриват;
- че `models.py` съвпада с миграциите (`alembic check`);
- че базата отказва непознат статус на задача;
- опашката (`tests/test_queue.py`): 8 работника вземат едновременно 20 задачи и никоя не е взета два пъти, закъснял резултат от стар опит не променя нищо, повторно приключване е безопасно.

## Вход с акаунт

Няма свободна регистрация (заданието, §14). Акаунтите се правят с команда, по един тестов за всяка роля: `planner` (планировчик) и `admin` (администратор). От папката `apps/api`, с пусната база:

```powershell
..\..\.venv\Scripts\python -m mova_api.users add planner@mova.test --role planner
..\..\.venv\Scripts\python -m mova_api.users add admin@mova.test --role admin
..\..\.venv\Scripts\python -m mova_api.users list
..\..\.venv\Scripts\python -m mova_api.users set-password planner@mova.test   # прекратява и всичките му сесии
```

Паролата (поне 10 знака) се пита два пъти и никъде не се показва. В скрипт може да дойде от `MOVA_NEW_PASSWORD`. Паролите не се записват в Git.

**Как работи входът:**
- `POST /api/auth/login` с `{email, password}` слага две бисквитки:
  - `mova_session`: **HttpOnly**, така че скриптовете на страницата не могат да я прочетат;
  - `mova_csrf`: четима, за да може страницата да я изпрати обратно.
- Всяка заявка, която променя нещо (засега `logout`), трябва да изпрати стойността на `mova_csrf` в заглавката `X-CSRF-Token`. Друг сайт може да накара браузъра да прати бисквитките ни, но не може да ги прочете, затова не може да сложи и заглавката.
- В базата се пазят само хешове:
  - **argon2id** за паролите;
  - SHA-256 за двата токена.
- Сесията изтича след `SESSION_HOURS` (12 ч.). На сървъра с HTTPS се слага `COOKIE_SECURE=true`.
- Грешен имейл и грешна парола получават един и същ отговор, за едно и също време, за да не може входът да издава кой има акаунт.

## Райони, сценарии и пускане (за сайта)

Първо районът се записва в базата, веднъж и след всяка промяна на мрежата. Нужна е мрежата от `python -m simulation.region` (папка `generated/`, не е в Git):

```powershell
docker compose exec api python -m mova_api.regions add /data/regions/meden-rudnik
```

Командата чете `region.json`, `interventions.json` и `generated/`, пази файловете по SHA-256 и намира ребрата на затворената улица в мрежата. Пази и линиите на улиците за картата.

Всички заявки искат вход. Тези, които променят нещо (POST), искат и заглавката `X-CSRF-Token`.

| Заявка | Какво прави |
|---|---|
| `GET /api/regions` | Районите, които могат да се пускат |
| `GET /api/regions/{slug}/network` | Улиците като GeoJSON |
| `GET /api/regions/{slug}/interventions` | Каталогът: кодовете (`C1a`…`C4`), разрешените двойки и забранените двойки с причината |
| `POST /api/scenarios` | `{region, interventions: ["C1a","C3"]}` → 201. Приема една намеса или една разрешена двойка. Иначе 422 с причината на български |
| `GET /api/scenarios/{id}` | Един сценарий |
| `POST /api/experiments` | `{scenario_id}` → 202. Създава задачи A (без промяна), B (затворена улица) и C (B + намесите, ако има). И трите са със същите входни файлове |
| `GET /api/experiments` | Последните 20 пускания на потребителя |
| `GET /api/experiments/{id}` | Статус и всяка задача (`done`/`total`). Сайтът пита тук, докато свърши |
| `GET /api/experiments/{id}/comparison` | Сравнението във формата на `packages/contracts` (A→B, A→C, B→C и улиците). Ако още не е готово или задача е паднала: 409 |

- Потребителят вижда само своите сценарии и пускания, а администраторът вижда всички. Чуждо id връща 404, също като несъществуващо.
- Сравнението се сглобява само ако резултатите са сравними: броят пътувания се събира, търсенето е еднакво, а входните файлове, SUMO и seed-овете съвпадат. Иначе API-то връща 500 със списък на проблемите и не показва числа.

### Линк само за четене (заданието, §10.5)

| Заявка | Какво прави |
|---|---|
| `POST /api/experiments/{id}/share` | Нов линк → 201 `{token, path, expires_at}`. Само за успешно завършено пускане, иначе 409 |
| `DELETE /api/experiments/{id}/share` | Спира всички линкове към това пускане → 204 |
| `GET /api/shared/{token}` | **Без вход.** Сравнението и кое пускане е. Непознат, изтекъл и спрян линк връщат еднакво 404 |

- Токенът е случаен и се показва само веднъж. В базата (`share_links`) се пази само SHA-256 на токена, както при сесиите.
- Линкът важи 30 дни (`SHARE_DAYS`). Гостът може само да чете: всички други заявки пак искат вход.
- В отговора без вход няма имейл на никого.

## Опашка от задачи за работниците (#16)

Работниците говорят само с API-то, никога направо с базата (§12.2). Всяка заявка носи `Authorization: Bearer <токен на работника>`.

| Заявка | Какво прави |
|---|---|
| `POST /internal/worker/claim` | Дава най-старата чакаща задача (200) или 204, ако няма. Задачата получава нов `attempt_id`, случаен токен на опита и срок (lease) 45 s по часовника на базата. |
| `POST /internal/jobs/{id}/heartbeat` | Удължава срока. Отговаря `cancel: true`, ако задачата е отменена. Изпраща се на всеки 10 s. |
| `POST /internal/jobs/{id}/complete` | Приема резултата на текущия опит. |
| `POST /internal/jobs/{id}/fail` | Записва неуспеха и кода на грешката. |

Две едновременни вземания никога не получават една и съща задача (`FOR UPDATE SKIP LOCKED`). Heartbeat, complete и fail се приемат само от текущия опит с валиден срок, иначе 409 с причина (`not_current_attempt`, `lease_expired`, `job_cancelled`…) и нищо не се променя. Повторно изпращане на вече приет резултат връща същия отговор.

Токени на работниците (базата пази само SHA-256 на токена):

```powershell
..\..\.venv\Scripts\python -m mova_api.workers add valeri-laptop   # показва токена само веднъж
..\..\.venv\Scripts\python -m mova_api.workers list
..\..\.venv\Scripts\python -m mova_api.workers revoke valeri-laptop
```

Връщането на задачи с изтекъл срок обратно в опашката и повторните опити идват с #23.

## Промяна в таблиците

Всяка промяна в `src/mova_api/models.py` има миграция:

```powershell
..\..\.venv\Scripts\alembic revision --autogenerate -m "какво се променя"
```

Генерираният файл в `migrations/versions/` се преглежда на ръка, преди да се запише. Таблиците са обща зона (AGENTS.md), затова промяната се обсъжда в PR.
