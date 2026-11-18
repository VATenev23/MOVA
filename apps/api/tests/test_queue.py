"""The job queue against a real PostgreSQL (brief §12.2–12.3, issue #16).

Needs TEST_DATABASE_URL, like test_migrations.py; skipped without it unless
REQUIRE_DB is set. FOR UPDATE SKIP LOCKED can't be checked without the real
database.
"""

import os
import threading
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from mova_api import queue, workers
from mova_api.db import get_session
from mova_api.main import app

API_DIR = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL")

if not URL and os.environ.get("REQUIRE_DB"):
    raise RuntimeError("REQUIRE_DB is set but TEST_DATABASE_URL is not")

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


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
        conn.execute(text("TRUNCATE job_attempts, jobs, experiments, scenarios, regions, users, workers CASCADE"))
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


def add_worker(engine, name="w1") -> tuple[str, str]:
    token = queue.new_token()
    with engine.begin() as conn:
        worker_id = conn.execute(text(
            "INSERT INTO workers (name, token_hash) VALUES (:n, :h) RETURNING id"
        ), {"n": name, "h": queue.token_hash(token)}).scalar_one()
    return str(worker_id), token


def add_experiment(engine, jobs: int = 1) -> tuple[str, list[str]]:
    """An experiment with `jobs` queued jobs, created one after the other (oldest first)."""
    with engine.begin() as conn:
        user = conn.execute(text(
            "INSERT INTO users (email, password_hash) VALUES (gen_random_uuid() || '@example.test', 'x') RETURNING id"
        )).scalar_one()
        region = conn.execute(text(
            "INSERT INTO regions (slug, name, bbox, data_level) "
            "VALUES (gen_random_uuid()::text, 'T', '{}', 'synthetic_fixture') RETURNING id"
        )).scalar_one()
        scenario = conn.execute(text(
            "INSERT INTO scenarios (region_id, owner_id, name, closed_osm_way) VALUES (:r, :u, 'T', 1) RETURNING id"
        ), {"r": region, "u": user}).scalar_one()
        experiment = conn.execute(text(
            "INSERT INTO experiments (scenario_id, created_by, kind) VALUES (:s, :u, 'compare') RETURNING id"
        ), {"s": scenario, "u": user}).scalar_one()
        ids = [conn.execute(text(
            "INSERT INTO jobs (experiment_id, scenario_key, params, created_at) "
            "VALUES (:e, 'A', CAST(:p AS jsonb), now() + make_interval(secs => :i)) RETURNING id"
        ), {"e": experiment, "p": f'{{"n": {i}}}', "i": i}).scalar_one() for i in range(jobs)]
    return str(experiment), [str(i) for i in ids]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def job_row(engine, job_id: str):
    with engine.connect() as conn:
        return conn.execute(text("SELECT * FROM jobs WHERE id = :j"), {"j": job_id}).one()


def experiment_row(engine, experiment_id: str):
    with engine.connect() as conn:
        return conn.execute(text("SELECT * FROM experiments WHERE id = :e"), {"e": experiment_id}).one()


def claim(client, token: str) -> dict:
    response = client.post("/internal/worker/claim", json={"engine_version": "Eclipse SUMO sumo 1.28.0"},
                           headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def attempt(job: dict) -> dict:
    return {"attempt_id": job["attempt_id"], "lease_token": job["lease_token"]}


# --- worker tokens --------------------------------------------------------

def test_every_call_needs_a_valid_worker_token(client, db):
    _, token = add_worker(db)
    assert client.post("/internal/worker/claim", json={}).status_code == 401
    assert client.post("/internal/worker/claim", json={}, headers=auth("made-up")).status_code == 401
    assert client.post("/internal/worker/claim", json={}, headers=auth(token)).status_code == 204
    with db.begin() as conn:
        conn.execute(text("UPDATE workers SET revoked_at = now()"))
    assert client.post("/internal/worker/claim", json={}, headers=auth(token)).status_code == 401


def test_cli_adds_and_revokes_workers(db, monkeypatch):
    monkeypatch.setattr(workers, "get_engine", lambda: db)
    token = workers.add("laptop")
    with db.connect() as conn:
        stored = conn.execute(text("SELECT token_hash FROM workers WHERE name = 'laptop'")).scalar_one()
    assert stored == queue.token_hash(token) and token not in stored  # only the hash is kept
    assert workers.revoke("laptop") is True
    assert workers.revoke("laptop") is False


# --- claim ----------------------------------------------------------------

def test_claim_gives_the_oldest_job_with_a_lease(client, db):
    worker_id, token = add_worker(db)
    experiment, jobs = add_experiment(db, jobs=2)
    job = claim(client, token)

    assert job["job_id"] == jobs[0] and job["params"] == {"n": 0}
    assert job["attempt"] == 1 and job["heartbeat_s"] == 10
    row = job_row(db, jobs[0])
    assert row.status == "running" and str(row.worker_id) == worker_id
    assert row.lease_token_hash == queue.token_hash(job["lease_token"])  # the token itself isn't stored
    with db.connect() as conn:
        lease_s = conn.execute(text("SELECT extract(epoch FROM lease_expires_at - claimed_at) FROM jobs "
                                    "WHERE id = :j"), {"j": jobs[0]}).scalar_one()
    assert float(lease_s) == 45  # on the database's clock
    assert experiment_row(db, experiment).status == "running"
    assert job_row(db, jobs[1]).status == "queued"


def test_claim_skips_a_job_another_claim_has_locked(client, db):
    _, token = add_worker(db)
    _, jobs = add_experiment(db, jobs=2)
    # Another claim is in the middle of taking the oldest job: its row is locked.
    with db.connect() as other:
        other.begin()
        other.execute(text("SELECT id FROM jobs WHERE id = :j FOR UPDATE"), {"j": jobs[0]})
        job = claim(client, token)  # doesn't wait for the lock, doesn't take the same job
        other.rollback()
    assert job["job_id"] == jobs[1]


def test_simultaneous_claims_never_get_the_same_job(db):
    """Issue #16, done when: 8 workers claim at the same moment, 20 jobs, no job twice."""
    workers_ = [add_worker(db, f"w{i}")[0] for i in range(8)]
    _, jobs = add_experiment(db, jobs=20)
    Session = sessionmaker(bind=db)
    start = threading.Barrier(len(workers_))
    claimed: list[str] = []
    lock = threading.Lock()

    def worker(worker_id):
        start.wait()
        with Session() as session:
            while (job := queue.claim(session, worker_id, lease_s=45)) is not None:
                with lock:
                    claimed.append(str(job.job_id))

    threads = [threading.Thread(target=worker, args=(w,)) for w in workers_]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(claimed) == len(set(claimed)) == 20
    assert set(claimed) == set(jobs)
    with db.connect() as conn:
        assert conn.execute(text("SELECT DISTINCT attempts FROM jobs")).scalars().all() == [1]


# --- heartbeat ------------------------------------------------------------

def test_heartbeat_extends_the_lease(client, db):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    job = claim(client, token)
    with db.begin() as conn:  # pretend 30 s have passed
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() + interval '15 seconds'"))
    response = client.post(f"/internal/jobs/{job_id}/heartbeat", json=attempt(job), headers=auth(token))
    assert response.status_code == 200 and response.json()["cancel"] is False
    with db.connect() as conn:
        left = conn.execute(text("SELECT extract(epoch FROM lease_expires_at - now()) FROM jobs")).scalar_one()
    assert 40 < float(left) <= 45


def test_heartbeat_with_a_wrong_token_or_expired_lease_is_refused(client, db):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    job = claim(client, token)
    wrong = {**attempt(job), "lease_token": "not-the-token"}
    response = client.post(f"/internal/jobs/{job_id}/heartbeat", json=wrong, headers=auth(token))
    assert response.status_code == 409 and response.json()["detail"] == {"reason": "not_current_attempt"}
    with db.begin() as conn:
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second'"))
    response = client.post(f"/internal/jobs/{job_id}/heartbeat", json=attempt(job), headers=auth(token))
    assert response.status_code == 409 and response.json()["detail"] == {"reason": "lease_expired"}


def test_heartbeat_tells_the_worker_to_stop_after_cancel(client, db):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    job = claim(client, token)
    with db.begin() as conn:  # what the cancel endpoint will do (#20)
        conn.execute(text("UPDATE jobs SET status = 'cancelled'"))
    response = client.post(f"/internal/jobs/{job_id}/heartbeat", json=attempt(job), headers=auth(token))
    assert response.status_code == 200 and response.json() == {"cancel": True, "lease_expires_at": None}
    response = client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(job), "result": {}},
                           headers=auth(token))
    assert response.status_code == 409 and response.json()["detail"] == {"reason": "job_cancelled"}


def test_unknown_job_is_404(client, db):
    _, token = add_worker(db)
    body = {"attempt_id": "00000000-0000-0000-0000-000000000000", "lease_token": "x"}
    response = client.post("/internal/jobs/00000000-0000-0000-0000-000000000000/heartbeat",
                           json=body, headers=auth(token))
    assert response.status_code == 404


# --- complete and fail ----------------------------------------------------

def test_complete_is_accepted_once_and_repeats_safely(client, db):
    _, token = add_worker(db)
    experiment, (job_id,) = add_experiment(db)
    job = claim(client, token)
    body = {**attempt(job), "result": {"expected": 10, "arrived": 10, "p90_time_s": None}}

    first = client.post(f"/internal/jobs/{job_id}/complete", json=body, headers=auth(token))
    again = client.post(f"/internal/jobs/{job_id}/complete", json=body, headers=auth(token))
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json() == {"status": "succeeded"}
    row = job_row(db, job_id)
    assert row.result == {"expected": 10, "arrived": 10, "p90_time_s": None}  # null stays null
    assert row.finished_at is not None

    other = {**body, "result": {"expected": 10, "arrived": 9}}
    response = client.post(f"/internal/jobs/{job_id}/complete", json=other, headers=auth(token))
    assert response.status_code == 409 and response.json()["detail"] == {"reason": "job_succeeded"}
    assert job_row(db, job_id).result["arrived"] == 10

    done = experiment_row(db, experiment)
    assert done.status == "succeeded" and done.finished_at is not None


def test_a_late_result_from_an_old_attempt_changes_nothing(client, db):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    old = claim(client, token)
    with db.begin() as conn:  # the lease ran out and the job went back to the queue (#23)
        conn.execute(text("UPDATE jobs SET status = 'queued', lease_expires_at = now() - interval '1 second'"))
    new = claim(client, token)
    assert new["attempt"] == 2 and new["attempt_id"] != old["attempt_id"]

    late = client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(old), "result": {"from": "old"}},
                       headers=auth(token))
    assert late.status_code == 409 and late.json()["detail"] == {"reason": "not_current_attempt"}
    assert job_row(db, job_id).status == "running"

    ok = client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(new), "result": {"from": "new"}},
                     headers=auth(token))
    assert ok.status_code == 200 and job_row(db, job_id).result == {"from": "new"}


def test_complete_after_the_lease_ran_out_is_refused(client, db):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    job = claim(client, token)
    with db.begin() as conn:
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second'"))
    response = client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(job), "result": {}},
                           headers=auth(token))
    assert response.status_code == 409 and response.json()["detail"] == {"reason": "lease_expired"}
    assert job_row(db, job_id).status == "running"


def test_fail_records_the_reason_and_fails_the_experiment(client, db):
    _, token = add_worker(db)
    experiment, (job_id,) = add_experiment(db)
    job = claim(client, token)
    body = {**attempt(job), "error_code": "sumo_exit_1", "error_message": "Error: invalid net"}
    first = client.post(f"/internal/jobs/{job_id}/fail", json=body, headers=auth(token))
    again = client.post(f"/internal/jobs/{job_id}/fail", json=body, headers=auth(token))
    assert first.json() == again.json() == {"status": "failed"}
    row = job_row(db, job_id)
    assert (row.status, row.error_code, row.error_message, row.result) == \
        ("failed", "sumo_exit_1", "Error: invalid net", None)
    assert experiment_row(db, experiment).status == "failed"


def test_experiment_finishes_only_with_its_last_job(client, db):
    _, token = add_worker(db)
    experiment, jobs = add_experiment(db, jobs=2)
    first, second = claim(client, token), claim(client, token)
    client.post(f"/internal/jobs/{jobs[0]}/complete", json={**attempt(first), "result": {}}, headers=auth(token))
    assert experiment_row(db, experiment).status == "running"
    client.post(f"/internal/jobs/{jobs[1]}/complete", json={**attempt(second), "result": {}}, headers=auth(token))
    assert experiment_row(db, experiment).status == "succeeded"


# --- inputs and artifacts (brief §12.4) --------------------------------------

@pytest.fixture
def store(tmp_path, monkeypatch):
    from mova_api import storage

    monkeypatch.setattr(storage, "root", lambda: tmp_path)
    return storage


def test_inputs_only_for_the_worker_running_the_job(client, db, store, tmp_path):
    _, mine = add_worker(db, "mine")
    _, other = add_worker(db, "other")
    _, (job_id,) = add_experiment(db)
    net = tmp_path / "base.net.xml"
    net.write_bytes(b"<net/>")
    digest = store.add_input(net)
    with db.begin() as conn:
        conn.execute(text("UPDATE jobs SET params = CAST(:p AS jsonb)"),
                     {"p": f'{{"inputs": [{{"role": "net", "name": "base.net.xml", "sha256": "{digest}"}}]}}'})
    claim(client, mine)

    listed = client.get(f"/internal/jobs/{job_id}/inputs", headers=auth(mine)).json()
    assert listed == [{"role": "net", "name": "base.net.xml", "sha256": digest, "size": 6,
                       "url": f"/internal/jobs/{job_id}/inputs/{digest}"}]
    assert client.get(listed[0]["url"], headers=auth(mine)).content == b"<net/>"
    # Another worker, or a file the job doesn't list, gets nothing.
    assert client.get(listed[0]["url"], headers=auth(other)).status_code == 409
    assert client.get(f"/internal/jobs/{job_id}/inputs/{'0' * 64}", headers=auth(mine)).status_code == 404


def test_artifacts_need_the_right_hash_and_complete_needs_the_artifacts(client, db, store):
    import hashlib

    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    job = claim(client, token)
    headers = {**auth(token), "X-Attempt-Id": job["attempt_id"], "X-Lease-Token": job["lease_token"],
               "Content-Type": "application/octet-stream"}
    content = b"trip_id,group,status\n"
    digest = hashlib.sha256(content).hexdigest()

    wrong = client.put(f"/internal/jobs/{job_id}/artifacts/trips.csv?sha256={'0' * 64}",
                       content=content, headers=headers)
    assert wrong.status_code == 422
    listed = {"name": "trips.csv", "sha256": digest, "size": len(content)}
    early = client.post(f"/internal/jobs/{job_id}/complete",
                        json={**attempt(job), "result": {"artifacts": [listed]}}, headers=auth(token))
    assert early.status_code == 422 and job_row(db, job_id).status == "running"

    ok = client.put(f"/internal/jobs/{job_id}/artifacts/trips.csv?sha256={digest}", content=content, headers=headers)
    assert ok.status_code == 200 and ok.json()["size"] == len(content)
    bad_name = client.put(f"/internal/jobs/{job_id}/artifacts/..%2Fescape?sha256={digest}",
                          content=content, headers=headers)
    assert bad_name.status_code in (404, 422)
    done = client.post(f"/internal/jobs/{job_id}/complete",
                       json={**attempt(job), "result": {"artifacts": [listed]}}, headers=auth(token))
    assert done.status_code == 200 and done.json() == {"status": "succeeded"}


def test_an_old_attempt_cannot_upload(client, db, store):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    old = claim(client, token)
    with db.begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'queued', lease_expires_at = now() - interval '1 second'"))
    claim(client, token)
    headers = {**auth(token), "X-Attempt-Id": old["attempt_id"], "X-Lease-Token": old["lease_token"],
               "Content-Type": "application/octet-stream"}
    response = client.put(f"/internal/jobs/{job_id}/artifacts/x.txt?sha256={'0' * 64}", content=b"x", headers=headers)
    assert response.status_code == 409 and response.json()["detail"] == {"reason": "not_current_attempt"}


# --- recovery (brief §12.3, issue #23) -----------------------------------------

def expire_lease(engine) -> None:
    """What happens when a worker dies: no heartbeat, the lease runs out."""
    with engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE status = 'running'"))


def attempts_of(engine, job_id: str) -> list[tuple]:
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text("""
            SELECT a.number, a.outcome, a.error_code, w.name FROM job_attempts a JOIN workers w ON w.id = a.worker_id
            WHERE a.job_id = :j ORDER BY a.number
        """), {"j": job_id})]


def test_an_expired_lease_goes_back_to_the_queue(client, db):
    _, dead = add_worker(db, "dead")
    _, alive = add_worker(db, "alive")
    _, (job_id,) = add_experiment(db)
    first = claim(client, dead)
    expire_lease(db)

    second = claim(client, alive)  # the claim sweeps the expired lease first
    assert second["job_id"] == job_id and second["attempt"] == 2
    assert second["attempt_id"] != first["attempt_id"]
    assert attempts_of(db, job_id) == [(1, "lease_expired", None, "dead"), (2, "running", None, "alive")]

    late = client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(first), "result": {"from": "dead"}},
                       headers=auth(dead))
    assert late.status_code == 409 and late.json()["detail"] == {"reason": "not_current_attempt"}
    done = client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(second), "result": {"from": "alive"}},
                       headers=auth(alive))
    assert done.json() == {"status": "succeeded"}
    assert job_row(db, job_id).result == {"from": "alive"}  # accepted exactly once, from the live attempt
    assert attempts_of(db, job_id)[-1] == (2, "succeeded", None, "alive")


def test_a_live_lease_is_never_taken_away(client, db):
    _, token = add_worker(db)
    _, (first_job, second_job) = add_experiment(db, jobs=2)
    claim(client, token)
    assert claim(client, token)["job_id"] == second_job
    row = job_row(db, first_job)
    assert (row.status, row.attempts) == ("running", 1)


def test_after_three_lost_leases_the_job_fails(client, db):
    _, token = add_worker(db)
    experiment, (job_id,) = add_experiment(db)
    for _ in range(3):
        claim(client, token)
        expire_lease(db)
    assert client.post("/internal/worker/claim", json={}, headers=auth(token)).status_code == 204
    row = job_row(db, job_id)
    assert (row.status, row.attempts, row.error_code) == ("failed", 3, "lease_expired")
    assert "3 attempts" in row.error_message
    assert [a[1] for a in attempts_of(db, job_id)] == ["lease_expired"] * 3
    assert experiment_row(db, experiment).status == "failed"


def test_only_a_temporary_failure_is_tried_again(client, db):
    _, token = add_worker(db)
    experiment, (job_id,) = add_experiment(db)
    first = claim(client, token)
    temporary = {**attempt(first), "error_code": "worker_io_error", "error_message": "disk full", "retryable": True}
    assert client.post(f"/internal/jobs/{job_id}/fail", json=temporary, headers=auth(token)).json() == \
        {"status": "queued"}
    # Sent again (lost reply): the same answer.
    assert client.post(f"/internal/jobs/{job_id}/fail", json=temporary, headers=auth(token)).json() == \
        {"status": "queued"}
    beat = client.post(f"/internal/jobs/{job_id}/heartbeat", json=attempt(first), headers=auth(token))
    assert beat.status_code == 409 and beat.json()["detail"] == {"reason": "attempt_ended"}
    assert experiment_row(db, experiment).status == "running"

    second = claim(client, token)
    assert second["attempt"] == 2
    permanent = {**attempt(second), "error_code": "netconvert_exit_1", "error_message": "invalid network"}
    assert client.post(f"/internal/jobs/{job_id}/fail", json=permanent, headers=auth(token)).json() == \
        {"status": "failed"}
    assert attempts_of(db, job_id) == [(1, "failed", "worker_io_error", "w1"), (2, "failed", "netconvert_exit_1", "w1")]
    assert experiment_row(db, experiment).status == "failed"


def test_a_temporary_failure_on_the_last_attempt_fails(client, db):
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    with db.begin() as conn:
        conn.execute(text("UPDATE jobs SET max_attempts = 1"))
    job = claim(client, token)
    body = {**attempt(job), "error_code": "worker_io_error", "retryable": True}
    assert client.post(f"/internal/jobs/{job_id}/fail", json=body, headers=auth(token)).json() == {"status": "failed"}
    assert job_row(db, job_id).status == "failed"


def test_success_after_a_retry_clears_the_old_error(client, db):
    _, token = add_worker(db)
    experiment, (job_id,) = add_experiment(db)
    first = claim(client, token)
    client.post(f"/internal/jobs/{job_id}/fail", json={**attempt(first), "error_code": "worker_io_error",
                                                       "retryable": True}, headers=auth(token))
    second = claim(client, token)
    client.post(f"/internal/jobs/{job_id}/complete", json={**attempt(second), "result": {}}, headers=auth(token))
    row = job_row(db, job_id)
    assert (row.status, row.error_code, row.attempts) == ("succeeded", None, 2)
    assert experiment_row(db, experiment).status == "succeeded"


def test_a_requeued_job_shows_no_old_error(client, db):
    """Waiting for its next attempt, the job isn't failed: the reason stays in job_attempts."""
    _, token = add_worker(db)
    _, (job_id,) = add_experiment(db)
    first = claim(client, token)
    body = {**attempt(first), "error_code": "worker_io_error", "error_message": "disk full", "retryable": True}
    assert client.post(f"/internal/jobs/{job_id}/fail", json=body, headers=auth(token)).json() == {"status": "queued"}
    row = job_row(db, job_id)
    assert (row.status, row.error_code, row.error_message) == ("queued", None, None)
    assert attempts_of(db, job_id) == [(1, "failed", "worker_io_error", "w1")]
