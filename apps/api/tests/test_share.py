"""Read-only share links (brief §10.5) against a real PostgreSQL.

Reuses the database, region and fake-worker helpers of test_experiments.py,
so it needs TEST_DATABASE_URL the same way.
"""

from fastapi.testclient import TestClient
from sqlalchemy import text

from mova_api.auth import CSRF_HEADER
from mova_api.main import app
from test_experiments import OTHER, engine, db, logged_in, run_queue, start  # noqa: F401  (fixtures)
from test_experiments import pytestmark  # noqa: F401  (skip without a database)


def finished(client, interventions=("C4",)) -> str:
    experiment = start(client, interventions)
    return experiment["id"]


def test_only_a_succeeded_experiment_can_be_shared(db):
    client = logged_in()
    experiment_id = finished(client)
    assert client.post(f"/api/experiments/{experiment_id}/share").status_code == 409  # still queued
    run_queue(db, fail_key="B")
    assert client.post(f"/api/experiments/{experiment_id}/share").status_code == 409  # a job failed


def test_a_guest_sees_the_shared_comparison_without_logging_in(db):
    client = logged_in()
    experiment_id = finished(client)
    run_queue(db)
    response = client.post(f"/api/experiments/{experiment_id}/share")
    assert response.status_code == 201, response.text
    link = response.json()
    assert link["path"] == f"/shared/{link['token']}"

    guest = TestClient(app)
    shared = guest.get(f"/api/shared/{link['token']}")
    assert shared.status_code == 200, shared.text
    assert shared.headers["cache-control"] == "no-store"
    body = shared.json()
    assert body["comparison"] == client.get(f"/api/experiments/{experiment_id}/comparison").json()
    assert body["experiment"]["interventions"] == ["C4"]
    assert "planner@mova.test" not in shared.text  # nobody's email in a public answer

    # The guest can read, nothing more.
    assert guest.get(f"/api/experiments/{experiment_id}").status_code == 401
    assert guest.post(f"/api/experiments/{experiment_id}/share").status_code == 401


def test_only_the_token_hash_is_stored(db):
    client = logged_in()
    experiment_id = finished(client)
    run_queue(db)
    token = client.post(f"/api/experiments/{experiment_id}/share").json()["token"]
    with db() as s:
        stored = s.execute(text("SELECT token_hash FROM share_links")).scalar_one()
    assert token not in stored and len(stored) == 64


def test_someone_elses_experiment_cannot_be_shared(db):
    client = logged_in()
    experiment_id = finished(client)
    run_queue(db)
    assert logged_in(OTHER).post(f"/api/experiments/{experiment_id}/share").status_code == 404


def test_sharing_needs_the_csrf_header(db):
    client = logged_in()
    experiment_id = finished(client)
    run_queue(db)
    del client.headers[CSRF_HEADER]
    assert client.post(f"/api/experiments/{experiment_id}/share").status_code == 403


def test_revoked_expired_and_unknown_links_answer_the_same_404(db):
    client = logged_in()
    experiment_id = finished(client)
    run_queue(db)
    first = client.post(f"/api/experiments/{experiment_id}/share").json()["token"]
    second = client.post(f"/api/experiments/{experiment_id}/share").json()["token"]
    guest = TestClient(app)

    with db() as s:
        s.execute(text("UPDATE share_links SET expires_at = now() - interval '1 second' "
                       "WHERE created_at = (SELECT min(created_at) FROM share_links)"))
        s.commit()
    expired = guest.get(f"/api/shared/{first}")
    assert guest.get(f"/api/shared/{second}").status_code == 200

    assert client.delete(f"/api/experiments/{experiment_id}/share").status_code == 204
    revoked = guest.get(f"/api/shared/{second}")
    unknown = guest.get("/api/shared/no-such-token")
    assert expired.status_code == revoked.status_code == unknown.status_code == 404
    assert expired.json() == revoked.json() == unknown.json()
