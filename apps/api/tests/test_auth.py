"""Login, sessions and CSRF against a real PostgreSQL (brief §13.1, §14).

Needs TEST_DATABASE_URL, like test_migrations.py; skipped without it unless
REQUIRE_DB is set.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from mova_api import users
from mova_api.auth import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, hash_password
from mova_api.config import get_settings
from mova_api.db import get_engine, get_session
from mova_api.main import app

API_DIR = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL")

if not URL and os.environ.get("REQUIRE_DB"):
    raise RuntimeError("REQUIRE_DB is set but TEST_DATABASE_URL is not")

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

EMAIL, PASSWORD = "planner@mova.test", "correct horse battery"


@pytest.fixture(scope="module")
def engine():
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.attributes["database_url"] = URL
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine(URL)
    yield engine
    engine.dispose()
    command.downgrade(config, "base")


@pytest.fixture
def db(engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE sessions, users CASCADE"))
        conn.execute(text("INSERT INTO users (email, password_hash) VALUES (:e, :p)"),
                     {"e": EMAIL, "p": hash_password(PASSWORD)})
    Session = sessionmaker(bind=engine)

    def session():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = session
    yield engine
    app.dependency_overrides.clear()


@pytest.fixture
def client(db):
    return TestClient(app)


def log_in(client, email=EMAIL, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def set_cookie_headers(response) -> dict[str, str]:
    """Set-Cookie header by cookie name, e.g. {"mova_session": "mova_session=...; HttpOnly; ..."}."""
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


def test_login_sets_an_httponly_session_cookie_and_a_readable_csrf_cookie(client):
    response = log_in(client)
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == EMAIL and body["user"]["role"] == "planner"

    cookies = set_cookie_headers(response)
    session_cookie, csrf_cookie = cookies[SESSION_COOKIE].lower(), cookies[CSRF_COOKIE].lower()
    assert "httponly" in session_cookie and "samesite=lax" in session_cookie
    assert "httponly" not in csrf_cookie  # the page must be able to read it
    assert client.cookies[CSRF_COOKIE] == body["csrf_token"]


def test_only_hashes_reach_the_database(client, db):
    response = log_in(client)
    with db.connect() as conn:
        stored_password = conn.execute(text("SELECT password_hash FROM users")).scalar_one()
        session = conn.execute(text("SELECT token_hash, csrf_token_hash FROM sessions")).one()
    assert stored_password.startswith("$argon2id$") and PASSWORD not in stored_password
    assert client.cookies[SESSION_COOKIE] not in session
    assert response.json()["csrf_token"] not in session


@pytest.mark.parametrize("email, password", [(EMAIL, "wrong password"), ("nobody@mova.test", PASSWORD)])
def test_wrong_password_and_unknown_email_get_the_same_answer(client, email, password):
    response = log_in(client, email, password)
    assert response.status_code == 401
    assert response.json() == {"detail": "wrong email or password"}
    assert SESSION_COOKIE not in client.cookies


def test_email_is_not_case_sensitive(client):
    assert log_in(client, "  Planner@MOVA.test ").status_code == 200


def test_me_needs_a_session(client):
    assert client.get("/api/me").status_code == 401
    log_in(client)
    response = client.get("/api/me")
    assert response.status_code == 200
    assert response.json()["user"]["email"] == EMAIL


def test_logout_needs_the_csrf_header(client):
    csrf = log_in(client).json()["csrf_token"]
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={CSRF_HEADER: "forged"}).status_code == 403
    assert client.get("/api/me").status_code == 200  # still logged in

    assert client.post("/api/auth/logout", headers={CSRF_HEADER: csrf}).status_code == 204
    assert client.get("/api/me").status_code == 401


def test_a_logged_out_token_stays_dead(client):
    csrf = log_in(client).json()["csrf_token"]
    token = client.cookies[SESSION_COOKIE]
    client.post("/api/auth/logout", headers={CSRF_HEADER: csrf})
    other = TestClient(app, cookies={SESSION_COOKIE: token})  # someone who copied the cookie
    assert other.get("/api/me").status_code == 401


def test_expired_session_is_refused(client, db):
    log_in(client)
    with db.begin() as conn:
        conn.execute(text("UPDATE sessions SET expires_at = now() - interval '1 second'"))
    assert client.get("/api/me").status_code == 401


def test_database_refuses_an_unknown_role(db):
    with pytest.raises(IntegrityError, match="ck_users_role_known"):
        with db.begin() as conn:
            conn.execute(text("INSERT INTO users (email, password_hash, role) VALUES ('x@mova.test', 'x', 'user')"))


def test_users_command_adds_accounts_and_a_new_password_ends_sessions(client, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        users.add("Admin@MOVA.test", "admin", "admin password 1")
        assert log_in(client, "admin@mova.test", "admin password 1").json()["user"]["role"] == "admin"
        assert client.get("/api/me").status_code == 200

        assert users.set_password("admin@mova.test", "admin password 2")
        assert client.get("/api/me").status_code == 401  # old session ended
        assert log_in(client, "admin@mova.test", "admin password 1").status_code == 401
        assert log_in(client, "admin@mova.test", "admin password 2").status_code == 200
    finally:
        get_settings.cache_clear()
        get_engine.cache_clear()
