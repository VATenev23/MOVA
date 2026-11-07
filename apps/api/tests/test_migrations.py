"""Migrations against a real PostgreSQL (brief §13.1).

Needs TEST_DATABASE_URL pointing at a database the tests may wipe (see
.env.example). Without it these tests are skipped, unless REQUIRE_DB is set,
in which case they fail, so CI can't pass without really running them.
"""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

API_DIR = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL")

if not URL and os.environ.get("REQUIRE_DB"):
    raise RuntimeError("REQUIRE_DB is set but TEST_DATABASE_URL is not")

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

TABLES = {"users", "regions", "scenarios", "experiments", "jobs"}


def alembic_config() -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.attributes["database_url"] = URL
    return config


@pytest.fixture
def migrated():
    config = alembic_config()
    command.downgrade(config, "base")  # start clean even after an aborted run
    command.upgrade(config, "head")
    engine = create_engine(URL)
    yield engine
    engine.dispose()
    command.downgrade(config, "base")


def test_upgrade_creates_every_table(migrated):
    assert TABLES <= set(inspect(migrated).get_table_names())


def test_models_match_the_migrations(migrated):
    # Fails if someone changes models.py without writing a migration.
    command.check(alembic_config())


def test_downgrade_removes_everything():
    config = alembic_config()
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = create_engine(URL)
    assert not TABLES & set(inspect(engine).get_table_names())
    engine.dispose()


def test_database_rejects_unknown_job_status(migrated):
    with migrated.begin() as db:
        user = db.execute(text(
            "insert into users (email, password_hash) values ('t@example.test', 'x') returning id"
        )).scalar_one()
        region = db.execute(text(
            "insert into regions (slug, name, bbox, data_level) "
            "values ('t', 'T', '{}', 'synthetic_fixture') returning id"
        )).scalar_one()
        scenario = db.execute(text(
            "insert into scenarios (region_id, owner_id, name, closed_osm_way) "
            "values (:r, :u, 'T', 332219043) returning id"
        ), {"r": region, "u": user}).scalar_one()
        experiment = db.execute(text(
            "insert into experiments (scenario_id, created_by, kind) values (:s, :u, 'compare') returning id"
        ), {"s": scenario, "u": user}).scalar_one()

    with pytest.raises(IntegrityError, match="ck_jobs_status_known"):
        with migrated.begin() as db:
            db.execute(text(
                "insert into jobs (experiment_id, scenario_key, params, status) "
                "values (:e, 'A', '{}', 'done')"
            ), {"e": experiment})
