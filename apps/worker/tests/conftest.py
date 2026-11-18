"""A live API (uvicorn on a free port) on the test database, for worker tests.

Needs TEST_DATABASE_URL (a database the tests may wipe), SUMO and the API
package installed (pip install -e "apps/api[dev]"). Skipped otherwise,
unless REQUIRE_DB / REQUIRE_SUMO say they must run.
"""

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
REPO = Path(__file__).resolve().parents[3]

try:
    from simulation.sumo import Sumo, SumoNotFoundError

    SUMO = Sumo.find()
except SumoNotFoundError:
    if os.environ.get("REQUIRE_SUMO"):
        raise
    SUMO = None

if not URL and os.environ.get("REQUIRE_DB"):
    raise RuntimeError("REQUIRE_DB is set but TEST_DATABASE_URL is not")

needs_api = [
    pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set"),
    pytest.mark.skipif(SUMO is None, reason="SUMO is not installed"),
]


@pytest.fixture(scope="session")
def api(tmp_path_factory):
    """Start the API once; yields helpers to seed jobs and look at the database."""
    if not URL or SUMO is None:
        pytest.skip("needs TEST_DATABASE_URL and SUMO")
    import uvicorn
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    storage = tmp_path_factory.mktemp("storage")
    os.environ["DATABASE_URL"] = URL
    os.environ["STORAGE_DIR"] = str(storage)
    # Short leases so the recovery tests don't wait 45 s for a dead worker's
    # lease to run out; heartbeats come often enough to keep live jobs.
    os.environ["LEASE_SECONDS"] = "3"
    os.environ["HEARTBEAT_SECONDS"] = "1"
    from mova_api.config import get_settings
    from mova_api.db import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()

    api_dir = REPO / "apps" / "api"
    config = Config(str(api_dir / "alembic.ini"))
    config.set_main_option("script_location", str(api_dir / "migrations"))
    config.attributes["database_url"] = URL
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    from mova_api.main import app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)

    engine = create_engine(URL)
    yield Api(f"http://127.0.0.1:{port}", engine, storage)
    server.should_exit = True
    thread.join(timeout=10)
    engine.dispose()
    command.downgrade(config, "base")


class Api:
    def __init__(self, url, engine, storage):
        self.url, self.engine, self.storage = url, engine, storage

    def reset(self):
        from sqlalchemy import text

        with self.engine.begin() as conn:
            conn.execute(text("TRUNCATE job_attempts, jobs, experiments, scenarios, regions, users, workers CASCADE"))

    def worker_token(self, name="test-worker") -> str:
        from mova_api import workers

        return workers.add(name)

    def enqueue(self, scenarios: list[dict], inputs: dict[str, Path], settings: dict) -> tuple[str, list[str]]:
        """One experiment with a job per scenario, all sharing the same input files."""
        from sqlalchemy import text

        from mova_api import storage

        files = [{"role": role, "name": path.name, "sha256": storage.add_input(path)}
                 for role, path in inputs.items()]
        with self.engine.begin() as conn:
            user = conn.execute(text("INSERT INTO users (email, password_hash) "
                                     "VALUES (gen_random_uuid() || '@example.test', 'x') RETURNING id")).scalar_one()
            region = conn.execute(text("INSERT INTO regions (slug, name, bbox, data_level) "
                                       "VALUES (gen_random_uuid()::text, 'T', '{}', 'working_model') "
                                       "RETURNING id")).scalar_one()
            scenario = conn.execute(text("INSERT INTO scenarios (region_id, owner_id, name, closed_osm_way) "
                                         "VALUES (:r, :u, 'T', 1) RETURNING id"), {"r": region, "u": user}).scalar_one()
            experiment = conn.execute(text("INSERT INTO experiments (scenario_id, created_by, kind) "
                                           "VALUES (:s, :u, 'compare') RETURNING id"),
                                      {"s": scenario, "u": user}).scalar_one()
            jobs = []
            for i, spec in enumerate(scenarios):
                params = {"region": "test", "scenario": spec, "settings": settings, "inputs": files}
                jobs.append(str(conn.execute(text(
                    "INSERT INTO jobs (experiment_id, scenario_key, params, created_at) "
                    "VALUES (:e, :k, CAST(:p AS jsonb), now() + make_interval(secs => :i)) RETURNING id"
                ), {"e": experiment, "k": spec["key"], "p": json.dumps(params), "i": i}).scalar_one()))
        return str(experiment), jobs

    def job(self, job_id):
        from sqlalchemy import text

        with self.engine.connect() as conn:
            return conn.execute(text("SELECT * FROM jobs WHERE id = :j"), {"j": job_id}).one()

    def attempts(self, job_id) -> list[tuple]:
        """(number, outcome, worker name) for every claim of the job."""
        from sqlalchemy import text

        with self.engine.connect() as conn:
            return [tuple(r) for r in conn.execute(text("""
                SELECT a.number, a.outcome, w.name FROM job_attempts a JOIN workers w ON w.id = a.worker_id
                WHERE a.job_id = :j ORDER BY a.number
            """), {"j": job_id})]

    def experiment_status(self, experiment_id) -> str:
        from sqlalchemy import text

        with self.engine.connect() as conn:
            return conn.execute(text("SELECT status FROM experiments WHERE id = :e"),
                                {"e": experiment_id}).scalar_one()
