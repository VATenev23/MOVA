"""POST /api/experiments/{id}/cancel (brief §12.3, §13.2) against a real PostgreSQL.

Uses the fixtures of test_experiments.py; workers are played by calling the queue.
"""

from sqlalchemy import text

from mova_api import queue
from test_experiments import OTHER, db, engine, logged_in, start, worker_result  # noqa: F401 (fixtures)


def worker_id(Session):
    with Session() as s:
        return s.execute(text("SELECT id FROM workers")).scalar_one()


def test_cancel_stops_queued_and_running_jobs(db):
    client = logged_in()
    experiment = start(client, ["C2"])  # A, B and C
    with db() as s:
        running = queue.claim(s, worker_id(db), 60)  # a worker is busy with A

    response = client.post(f"/api/experiments/{experiment['id']}/cancel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "cancelled" and body["finished_at"]
    assert {j["key"]: j["status"] for j in body["jobs"]} == {"A": "cancelled", "B": "cancelled", "C": "cancelled"}

    with db() as s:
        # No worker gets anything from it any more.
        assert queue.claim(s, worker_id(db), 60) is None
        # The busy worker learns it at its next heartbeat, and its late result is refused.
        assert queue.heartbeat(s, running.job_id, running.attempt_id, running.lease_token, 60)["cancel"] is True
        try:
            queue.complete(s, running.job_id, running.attempt_id, running.lease_token, worker_result(running.params))
            raise AssertionError("a cancelled job must not accept a result")
        except queue.QueueConflict as conflict:
            assert conflict.reason == "job_cancelled"
        outcome = s.execute(text("SELECT outcome FROM job_attempts WHERE id = :a"),
                            {"a": running.attempt_id}).scalar_one()
    assert outcome == "cancelled"


def test_cancelling_twice_is_fine(db):
    client = logged_in()
    experiment = start(client)
    assert client.post(f"/api/experiments/{experiment['id']}/cancel").status_code == 200
    again = client.post(f"/api/experiments/{experiment['id']}/cancel")
    assert again.status_code == 200 and again.json()["status"] == "cancelled"


def test_a_finished_run_cant_be_cancelled(db):
    client = logged_in()
    experiment = start(client)
    with db() as s:
        while (job := queue.claim(s, worker_id(db), 60)) is not None:
            queue.complete(s, job.job_id, job.attempt_id, job.lease_token, worker_result(job.params))
    response = client.post(f"/api/experiments/{experiment['id']}/cancel")
    assert response.status_code == 409 and response.json()["detail"]["reason"] == "experiment_succeeded"


def test_only_the_owner_can_cancel_and_csrf_is_required(db):
    owner = logged_in()
    experiment = start(owner)
    assert logged_in(OTHER).post(f"/api/experiments/{experiment['id']}/cancel").status_code == 404
    no_csrf = logged_in()
    no_csrf.headers.pop("X-CSRF-Token")
    assert no_csrf.post(f"/api/experiments/{experiment['id']}/cancel").status_code == 403
    assert owner.get(f"/api/experiments/{experiment['id']}").json()["status"] == "queued"


def test_a_cancelled_search_doesnt_start_stage_two(db):
    client = logged_in()
    scenario = client.post("/api/scenarios", json={"region": "meden-rudnik", "interventions": []}).json()
    experiment = client.post("/api/experiments", json={"scenario_id": scenario["id"], "kind": "find_variants"}).json()
    with db() as s:
        job = queue.claim(s, worker_id(db), 60)
    client.post(f"/api/experiments/{experiment['id']}/cancel")
    with db() as s:
        jobs = s.execute(text("SELECT count(*) FROM jobs WHERE experiment_id = :e"), {"e": experiment["id"]}).scalar()
        assert queue.claim(s, worker_id(db), 60) is None
    assert jobs == experiment["total"]  # nothing new was queued
    assert job is not None
