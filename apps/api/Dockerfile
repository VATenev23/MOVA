# Built from the repository root (compose.yaml: context "."), because the API
# also installs packages/simulation: „Намери варианти“ judges candidates with
# the same rules as the command-line search (search.py, decision 0003).
FROM python:3.12-slim

WORKDIR /app
COPY packages/simulation /tmp/simulation
COPY apps/api/pyproject.toml ./
COPY apps/api/src ./src
RUN pip install --no-cache-dir /tmp/simulation . && rm -rf /tmp/simulation

COPY apps/api/alembic.ini ./
COPY apps/api/migrations ./migrations

EXPOSE 8000
# Bring the schema up to date, then serve. A failed migration stops the container.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn mova_api.main:app --host 0.0.0.0 --port 8000"]
