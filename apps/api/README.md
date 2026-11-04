# apps/api — MOVA API

FastAPI + PostgreSQL + SQLAlchemy + Alembic. Засега има скелет:
- проверка на здравето `GET /api/health`;
- таблиците от заданието (§13.1): `users`, `regions`, `scenarios`, `experiments`, `jobs`.

Входът, сценариите, експериментите и опашката от задачи идват в следващите PR-и.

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
- че базата отказва непознат статус на задача.

## Промяна в таблиците

Всяка промяна в `src/mova_api/models.py` има миграция:

```powershell
..\..\.venv\Scripts\alembic revision --autogenerate -m "какво се променя"
```

Генерираният файл в `migrations/versions/` се преглежда на ръка, преди да се запише. Таблиците са обща зона (AGENTS.md), затова промяната се обсъжда в PR.
