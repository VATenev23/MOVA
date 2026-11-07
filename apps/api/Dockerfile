FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir .

COPY alembic.ini ./
COPY migrations ./migrations

EXPOSE 8000
# Bring the schema up to date, then serve. A failed migration stops the container.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn mova_api.main:app --host 0.0.0.0 --port 8000"]
