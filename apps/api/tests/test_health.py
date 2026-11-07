"""The health endpoint, without a database (the check is replaced)."""

from fastapi.testclient import TestClient

from mova_api.db import database_ok
from mova_api.main import app


def client_with_database(ok: bool) -> TestClient:
    app.dependency_overrides[database_ok] = lambda: ok
    return TestClient(app)


def teardown_function():
    app.dependency_overrides.clear()


def test_health_ok_when_database_answers():
    response = client_with_database(True).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_is_503_when_database_is_down():
    response = client_with_database(False).get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unavailable"}
