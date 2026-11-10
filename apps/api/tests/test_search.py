"""„Намери варианти“ on the job queue (search.py) against a real PostgreSQL.

Reuses the database, region and login helpers of test_experiments.py, so it
needs TEST_DATABASE_URL the same way. Workers are played by calling the
queue directly; each run's numbers are the fixture's, shifted per candidate
so the outcome is known in advance.
"""

import json

import jsonschema
from sqlalchemy import text

from mova_api import queue
from test_experiments import REPO, engine, db, logged_in, start, worker_result  # noqa: F401  (fixtures)
from test_experiments import pytestmark  # noqa: F401  (skip without a database)

SCHEMA = json.loads((REPO / "packages" / "contracts" / "variants.schema.json").read_text(encoding="utf-8"))
CANDIDATES = 9  # 5 single items + 4 agreed pairs in data/regions/meden-rudnik/interventions.json
LEVELS = 3  # 0.8, 1.0, 1.2


def search(client) -> dict:
    scenario = client.post("/api/scenarios", json={"region": "meden-rudnik", "interventions": []}).json()
    response = client.post("/api/experiments", json={"scenario_id": scenario["id"], "kind": "find_variants"})
    assert response.status_code == 202, response.text
    return response.json()


def play(Session, outcome, report_level=True) -> list[dict]:
    """Claim and finish every job, stage 2 included. `outcome(name, level, seed)` says how each run went:
    a number of seconds to subtract from every trip time, "teleports", or "cuts_access"."""
    seen = []
    with Session() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        while (job := queue.claim(s, worker, 60)) is not None:
            found = job.params["search"]
            seen.append(found)
            how = outcome(found["candidate"], found["level"], found["seed"])
            if how == "cuts_access":
                queue.fail(s, job.job_id, job.attempt_id, job.lease_token, "cuts_access", "cuts off 3 zones")
                continue
            result = worker_result(job.params)
            if report_level:  # what apps/worker reports since traffic levels (#65)
                result["demand_level"] = found["level"]
            scenario = result["scenario"]
            if how == "teleports":
                scenario["quality"] = {"passed": False, "teleports": 3, "reasons": [{"code": "teleports", "count": 3}]}
            elif how:
                for group in scenario["groups"].values():
                    for field in ("mean_time_s", "p90_time_s"):
                        if group[field] is not None:
                            group[field] -= how
            queue.complete(s, job.job_id, job.attempt_id, job.lease_token, result)
    return seen


def realistic(name, level, seed):
    """C2 saves 5 s everywhere, C1b cuts off zones, and at 1.2 the network jams even for B."""
    if level == 1.2:
        return "teleports"
    if name == "C1b":
        return "cuts_access"
    return 5 if name == "C2" else 0


def test_search_runs_every_candidate_then_reruns_the_finalists(db):
    client = logged_in()
    started = search(client)
    assert started["kind"] == "find_variants" and started["stage"] == 1
    assert started["total"] == LEVELS * (2 + CANDIDATES)  # A, B and every candidate at each level

    seen = play(db, realistic)
    experiment = client.get(f"/api/experiments/{started['id']}").json()
    assert experiment["status"] == "succeeded" and experiment["stage"] == 2
    stage2 = [s for s in seen if s["stage"] == 2]
    assert sorted({s["candidate"] for s in stage2}) == ["B", "C2"]
    assert len(stage2) == LEVELS * 2 * 2  # B and the one finalist, seeds 43 and 44, every level
    assert experiment["total"] == 45  # the same count as the command-line search (decision 0003)

    document = client.get(f"/api/experiments/{started['id']}/variants").json()
    jsonschema.validate(document, SCHEMA)
    [finalist] = document["finalists"]
    assert finalist["name"] == "C2" and finalist["confirmed"]
    # B jams at 1.2, so only 0.8 and 1.0 judge: 2 levels x 3 seeds.
    assert finalist["compared_runs"] == finalist["faster_in_runs"] == 6
    assert finalist["mean_change_s"] == -5
    verdicts = {v["name"]: v for v in document["stage1"]}
    assert not verdicts["C1b"]["valid"] and "cuts_access" in " ".join(verdicts["C1b"]["why_invalid"])
    assert verdicts["C1a"]["dominated_by"] == "B"  # no better than doing nothing
    assert "traffic 1.2, seed 42" in verdicts["C2"]["out_of_range"]
    assert {r["candidate"] for r in document["runs"] if "cuts_access" in r["reasons"]} == {"C1b"}


def test_a_finalist_has_its_own_comparison_for_the_map(db):
    client = logged_in()
    experiment_id = search(client)["id"]
    play(db, realistic)

    comparison = client.get(f"/api/experiments/{experiment_id}/variants/C2/comparison")
    assert comparison.status_code == 200, comparison.text
    body = comparison.json()
    assert [s["key"] for s in body["scenarios"]] == ["A", "B", "C"]
    assert ("B", "C") in {(c["base"], c["variant"]) for c in body["comparisons"]}
    assert client.get(f"/api/experiments/{experiment_id}/variants/C1a/comparison").status_code == 404
    assert client.get(f"/api/experiments/{experiment_id}/comparison").status_code == 409


def test_nothing_better_than_doing_nothing_ends_after_stage_1(db):
    client = logged_in()
    experiment_id = search(client)["id"]
    seen = play(db, lambda name, level, seed: 0)
    assert all(s["stage"] == 1 for s in seen)
    experiment = client.get(f"/api/experiments/{experiment_id}").json()
    assert experiment["status"] == "succeeded" and experiment["total"] == LEVELS * (2 + CANDIDATES)
    document = client.get(f"/api/experiments/{experiment_id}/variants").json()
    jsonschema.validate(document, SCHEMA)
    assert document["finalists"] == []
    assert all(v["dominated_by"] == "B" for v in document["stage1"])


def test_a_search_starts_from_the_closure_alone(db):
    client = logged_in()
    scenario = client.post("/api/scenarios", json={"region": "meden-rudnik", "interventions": ["C3"]}).json()
    response = client.post("/api/experiments", json={"scenario_id": scenario["id"], "kind": "find_variants"})
    assert response.status_code == 422
    with db() as s:
        assert s.execute(text("SELECT count(*) FROM experiments")).scalar_one() == 0


def test_the_result_waits_for_the_search_and_belongs_to_its_owner(db):
    client = logged_in()
    experiment_id = search(client)["id"]
    assert client.get(f"/api/experiments/{experiment_id}/variants").status_code == 409
    play(db, realistic)
    other = logged_in("other@mova.test")
    assert other.get(f"/api/experiments/{experiment_id}/variants").status_code == 404
    # A comparison experiment has no variants.
    compare_id = start(client)["id"]
    assert client.get(f"/api/experiments/{compare_id}/variants").status_code == 409


def test_a_worker_that_ignores_the_traffic_level_is_refused(db):
    """An older worker runs the full trip file whatever the level says: its numbers must not be shown."""
    client = logged_in()
    experiment_id = search(client)["id"]
    play(db, realistic, report_level=False)
    response = client.get(f"/api/experiments/{experiment_id}/variants")
    assert response.status_code == 500
    assert "update the worker" in " ".join(response.json()["detail"]["problems"])
