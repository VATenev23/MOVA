"""Regions, scenarios, experiments and the comparison against a real PostgreSQL.

Needs TEST_DATABASE_URL, like test_auth.py. Workers are played by calling
queue.claim / queue.complete directly with results in the worker's shape,
so no SUMO is needed here (apps/worker's tests run the real thing).
"""

import copy
import json
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from mova_api import queue, storage
from mova_api.auth import CSRF_HEADER, hash_password
from mova_api.config import get_settings
from mova_api.db import get_session
from mova_api.main import app

API_DIR = Path(__file__).resolve().parents[1]
REPO = API_DIR.parents[1]
REGION_DIR = REPO / "data" / "regions" / "meden-rudnik"
FIXTURE = json.loads((REGION_DIR / "fixtures" / "comparison.v1.json").read_text(encoding="utf-8"))
URL = os.environ.get("TEST_DATABASE_URL")

if not URL and os.environ.get("REQUIRE_DB"):
    raise RuntimeError("REQUIRE_DB is set but TEST_DATABASE_URL is not")

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

PASSWORD = "correct horse battery"
PLANNER, OTHER, ADMIN = "planner@mova.test", "other@mova.test", "admin@mova.test"
CLOSED = next(s for s in FIXTURE["scenarios"] if s["key"] == "B")["closed_edges"]


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    os.environ["STORAGE_DIR"] = str(tmp_path_factory.mktemp("storage"))
    get_settings.cache_clear()
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.attributes["database_url"] = URL
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine(URL)
    yield engine
    engine.dispose()
    command.downgrade(config, "base")
    os.environ.pop("STORAGE_DIR")
    get_settings.cache_clear()


def _region_config(tmp: Path) -> dict:
    """A region like Meden Rudnik's, with small stand-in files (the API never reads them)."""
    def stored(name, content):
        path = tmp / name
        path.write_text(content, encoding="utf-8")
        return storage.add_input(path)

    geometry = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": f["geometry"],
         "properties": {k: f["properties"][k] for k in ("edge_id", "name", "length_m")}}
        for f in FIXTURE["streets"]["features"]
    ]}
    return {
        "closure": {"street": "Петрова нива", "osm_way": 332219043, "closed_edges": CLOSED},
        "simulation": {"end_s": 3600, "seed": 42},
        "inputs": [{"role": "net", "name": "base.net.xml", "sha256": stored("net", "<net/>")},
                   {"role": "trips", "name": "trips.xml", "sha256": stored("trips", "<routes/>")},
                   {"role": "catalog", "name": "interventions.json",
                    "sha256": stored("catalog", (REGION_DIR / "interventions.json").read_text(encoding="utf-8"))}],
        "streets_sha256": stored("streets", json.dumps(geometry)),
        "catalog": json.loads((REGION_DIR / "interventions.json").read_text(encoding="utf-8")),
    }


@pytest.fixture
def db(engine, tmp_path):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE jobs, experiments, scenarios, regions, sessions, users, workers CASCADE"))
        for email, role in ((PLANNER, "planner"), (OTHER, "planner"), (ADMIN, "admin")):
            conn.execute(text("INSERT INTO users (email, password_hash, role) VALUES (:e, :p, :r)"),
                         {"e": email, "p": hash_password(PASSWORD), "r": role})
        conn.execute(text("""
            INSERT INTO regions (slug, name, bbox, data_level, config)
            VALUES ('meden-rudnik', 'ж.к. Меден рудник, Бургас', '{"south": 42.45, "west": 27.41,
                    "north": 42.46, "east": 27.42}', 'working_model', CAST(:c AS jsonb))
        """), {"c": json.dumps(_region_config(tmp_path), ensure_ascii=False)})
        conn.execute(text("INSERT INTO workers (name, token_hash) VALUES ('w', 'x')"))
    Session = sessionmaker(bind=engine)

    def session():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = session
    yield Session
    app.dependency_overrides.clear()


def logged_in(email=PLANNER) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    client.headers[CSRF_HEADER] = response.json()["csrf_token"]
    return client


def start(client, interventions=()) -> dict:
    scenario = client.post("/api/scenarios", json={"region": "meden-rudnik", "interventions": list(interventions)})
    assert scenario.status_code == 201, scenario.text
    experiment = client.post("/api/experiments", json={"scenario_id": scenario.json()["id"]})
    assert experiment.status_code == 202, experiment.text
    return experiment.json()


def run_queue(Session, fail_key=None) -> dict[str, dict]:
    """Play the worker: claim every queued job and finish it. Returns the params each job got."""
    seen = {}
    with Session() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        while (job := queue.claim(s, worker, 60)) is not None:
            seen[job.scenario_key] = job.params
            if job.scenario_key == fail_key:
                queue.fail(s, job.job_id, job.attempt_id, job.lease_token, "sumo_exit_1", "SUMO stopped")
            else:
                queue.complete(s, job.job_id, job.attempt_id, job.lease_token, worker_result(job.params))
    return seen


def worker_result(params: dict) -> dict:
    """What mova_worker.job.run reports: A and B from the fixture, C a copy of B with interventions."""
    key = params["scenario"]["key"]
    source = {s["key"]: s for s in FIXTURE["scenarios"]}["A" if key == "A" else "B"]
    scenario = {**copy.deepcopy(source), "key": key, "label": params["scenario"]["label"]}
    if key == "C":
        scenario["interventions"] = [{"id": "C1", "variant": "a", "label": "…", "changes_routes": False,
                                      "edge_ids": [], "point": [27.42, 42.46]}]
    edges = {f["properties"]["edge_id"]: f["properties"]["scenarios"]["A" if key == "A" else "B"]
             for f in FIXTURE["streets"]["features"]}
    return {"schema_version": 1, "region": params["region"], "scenario": scenario, "edges": edges,
            "intervention_table": [], "input_hashes": {i["name"]: i["sha256"] for i in params["inputs"]},
            "engine_version": "Eclipse SUMO sumo 1.28.0", "application_revision": "abc",
            "seeds": {"routing": 42, "simulation": 42}, "simulation_window": {"begin_s": 0, "end_s": 3600},
            "artifacts": []}


def test_everything_needs_a_login(db):
    client = TestClient(app)
    for path in ("/api/regions", "/api/regions/meden-rudnik/interventions", "/api/experiments"):
        assert client.get(path).status_code == 401


def test_regions_network_and_catalog(db):
    client = logged_in()
    [region] = client.get("/api/regions").json()
    assert region["slug"] == "meden-rudnik" and region["closure"]["closed_edges"] == CLOSED
    network = client.get("/api/regions/meden-rudnik/network").json()
    assert len(network["features"]) == len(FIXTURE["streets"]["features"])
    catalog = client.get("/api/regions/meden-rudnik/interventions").json()
    assert [i["code"] for i in catalog["items"]] == ["C1a", "C1b", "C2", "C3", "C4"]
    assert ["C2", "C4"] in [p["items"] for p in catalog["excluded_pairs"]]
    assert client.get("/api/regions/nowhere/interventions").status_code == 404


def test_changes_need_the_csrf_header(db):
    client = logged_in()
    del client.headers[CSRF_HEADER]
    assert client.post("/api/scenarios", json={"region": "meden-rudnik"}).status_code == 403


def test_a_refused_choice_creates_nothing(db):
    client = logged_in()
    response = client.post("/api/scenarios", json={"region": "meden-rudnik", "interventions": ["C2", "C4"]})
    assert response.status_code == 422
    assert "не е разрешена двойка" in response.json()["detail"]
    with db() as s:
        assert s.execute(text("SELECT count(*) FROM scenarios")).scalar_one() == 0


def test_experiment_plans_a_b_c_with_the_same_inputs(db):
    client = logged_in()
    experiment = start(client, ["C3", "C1a"])
    assert experiment["status"] == "queued" and experiment["total"] == 3 and experiment["done"] == 0
    assert [j["key"] for j in experiment["jobs"]] == ["A", "B", "C"]

    params = run_queue(db)
    assert list(params) == ["A", "B", "C"]  # oldest first: A starts first
    assert "closed_edges" not in params["A"]["scenario"]
    assert params["B"]["scenario"]["closed_edges"] == CLOSED
    assert params["C"]["scenario"]["closed_edges"] == CLOSED
    assert params["C"]["scenario"]["interventions"] == ["C1a", "C3"]  # catalog order
    assert params["A"]["inputs"] == params["B"]["inputs"] == params["C"]["inputs"]  # identical demand


def test_only_the_closure_runs_a_and_b(db):
    experiment = start(logged_in())
    assert [j["key"] for j in experiment["jobs"]] == ["A", "B"]


def test_comparison_appears_when_every_job_succeeded(db):
    client = logged_in()
    experiment = start(client, ["C1a"])
    url = f"/api/experiments/{experiment['id']}"
    assert client.get(url + "/comparison").status_code == 409  # still queued

    run_queue(db)
    status = client.get(url).json()
    assert status["status"] == "succeeded" and status["done"] == status["total"] == 3

    document = client.get(url + "/comparison").json()
    assert document["experiment_id"] == experiment["id"]
    assert document["data_level"] == "working_model"
    assert [s["key"] for s in document["scenarios"]] == ["A", "B", "C"]
    assert [(c["base"], c["variant"]) for c in document["comparisons"]] == [("A", "B"), ("A", "C"), ("B", "C")]
    fixture_ab = FIXTURE["comparisons"][0]["groups"]
    assert document["comparisons"][0]["groups"] == fixture_ab  # same numbers as the command line
    street = document["streets"]["features"][0]["properties"]
    assert set(street["scenarios"]) == {"A", "B", "C"}
    closed = [f for f in document["streets"]["features"] if f["properties"]["edge_id"] in CLOSED]
    assert closed and all(f["properties"]["closed_in"] == ["B", "C"] for f in closed)


def test_comparison_matches_the_contract(db):
    jsonschema = pytest.importorskip("jsonschema")
    client = logged_in()
    experiment = start(client)
    run_queue(db)
    document = client.get(f"/api/experiments/{experiment['id']}/comparison").json()
    schema = json.loads((REPO / "packages" / "contracts" / "comparison.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(document, schema)


def test_a_failed_job_means_no_comparison(db):
    client = logged_in()
    experiment = start(client, ["C2"])
    run_queue(db, fail_key="B")
    status = client.get(f"/api/experiments/{experiment['id']}").json()
    assert status["status"] == "failed"
    b = next(j for j in status["jobs"] if j["key"] == "B")
    assert b["error_code"] == "sumo_exit_1" and b["error_message"] == "SUMO stopped"
    response = client.get(f"/api/experiments/{experiment['id']}/comparison")
    assert response.status_code == 409 and response.json()["detail"]["status"] == "failed"


def test_results_from_different_inputs_are_never_compared(db):
    client = logged_in()
    experiment = start(client)
    run_queue(db)
    with db() as s:
        s.execute(text("""
            UPDATE jobs SET result = jsonb_set(result, '{input_hashes,trips.xml}', '"0000"')
            WHERE scenario_key = 'B'
        """))
        s.commit()
    response = client.get(f"/api/experiments/{experiment['id']}/comparison")
    assert response.status_code == 500
    assert "the scenarios differ in input_hashes" in response.json()["detail"]["problems"]


def test_other_users_cant_see_my_runs_but_an_admin_can(db):
    mine = logged_in()
    experiment = start(mine)
    other, admin = logged_in(OTHER), logged_in(ADMIN)
    for path in (f"/api/experiments/{experiment['id']}", f"/api/scenarios/{experiment['scenario_id']}"):
        assert other.get(path).status_code == 404
        assert admin.get(path).status_code == 200
    assert other.get("/api/experiments").json() == []
    assert [e["id"] for e in mine.get("/api/experiments").json()] == [experiment["id"]]
    # Someone else's scenario can't be run either.
    assert other.post("/api/experiments", json={"scenario_id": experiment["scenario_id"]}).status_code == 404


def test_a_dead_workers_job_waits_again_even_with_no_worker_left(db):
    """The status poll itself sweeps expired leases (queue.sweep_expired), so nothing stays "running" forever."""
    client = logged_in()
    experiment = start(client)
    with db() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        queue.claim(s, worker, 60)  # the worker takes A, then dies
        s.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE status = 'running'"))
        s.commit()
    jobs = client.get(f"/api/experiments/{experiment['id']}").json()["jobs"]
    assert [(j["key"], j["status"]) for j in jobs] == [("A", "queued"), ("B", "queued")]
