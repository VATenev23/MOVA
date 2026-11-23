"""GET /api/workers and the worker name on each job: the distributed part, visible in the site.

Uses the fixtures of test_experiments.py (a real PostgreSQL; workers played by
calling the queue directly, so no SUMO).
"""

from sqlalchemy import text

from mova_api import queue
from test_experiments import OTHER, db, engine, logged_in, start, worker_result  # noqa: F401 (fixtures)


def seen_now(Session, name="w"):
    """What the API does on every worker call (internal.current_worker)."""
    with Session() as s:
        s.execute(text("UPDATE workers SET last_seen_at = now(), engine_version = 'Eclipse SUMO sumo 1.28.0' "
                       "WHERE name = :n"), {"n": name})
        s.commit()


def test_needs_a_login(db):
    from fastapi.testclient import TestClient

    from mova_api.main import app

    assert TestClient(app).get("/api/workers").status_code == 401


def test_a_worker_that_never_called_is_offline(db):
    [worker] = logged_in().get("/api/workers").json()
    assert worker == {"name": "w", "online": False, "last_seen_s": None, "engine_version": None,
                      "jobs_last_hour": 0, "current": None}


def test_a_busy_worker_shows_its_job_and_hides_others_experiment(db):
    owner = logged_in()
    experiment = start(owner)
    seen_now(db)
    with db() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        job = queue.claim(s, worker, 60)

    [mine] = owner.get("/api/workers").json()
    assert mine["online"] is True and mine["last_seen_s"] < 30
    assert mine["engine_version"] == "Eclipse SUMO sumo 1.28.0"
    assert mine["current"]["scenario_key"] == "A"
    assert mine["current"]["experiment_id"] == experiment["id"]

    # Another planner sees that the worker is busy, but not whose experiment it is.
    [theirs] = logged_in(OTHER).get("/api/workers").json()
    assert theirs["current"]["scenario_key"] == "A" and theirs["current"]["experiment_id"] is None

    # The run's status says which machine took each job.
    jobs = {j["key"]: j for j in owner.get(f"/api/experiments/{experiment['id']}").json()["jobs"]}
    assert jobs["A"]["worker"] == "w" and jobs["B"]["worker"] is None

    with db() as s:
        queue.complete(s, job.job_id, job.attempt_id, job.lease_token, worker_result(job.params))
    [after] = owner.get("/api/workers").json()
    assert after["current"] is None and after["jobs_last_hour"] == 1


def test_a_revoked_worker_is_not_listed(db):
    with db() as s:
        s.execute(text("UPDATE workers SET revoked_at = now()"))
        s.commit()
    assert logged_in().get("/api/workers").json() == []
