"""Bus wiring in the API (decision 0005): region registration, the switch, the comparison rules.

Needs TEST_DATABASE_URL like test_experiments.py, whose database, region and login
helpers it reuses (only the registration tests below work without a database).
Workers are played by calling the queue directly, with results in the worker's
shape; the bus numbers are the made-up ones of
packages/contracts/examples/comparison.transit.example.json (data level
synthetic_fixture), so nothing here is a real bus result.
"""

import copy
import json
import os

import jsonschema
import pytest
from sqlalchemy import text

from mova_api import comparison, queue, regions, storage
from mova_api.config import get_settings
from simulation.contract import transit_problems
from simulation.transit import TransitError
from test_experiments import CLOSED, FIXTURE, REGION_DIR, REPO, engine, db, logged_in, worker_result  # noqa: F401
from test_experiments import URL

TRANSIT_FILE = REGION_DIR / "transit.json"
LINES = json.loads(TRANSIT_FILE.read_text(encoding="utf-8"))["lines"]
EXAMPLE = json.loads((REPO / "packages" / "contracts" / "examples" / "comparison.transit.example.json")
                     .read_text(encoding="utf-8"))
SCHEMA = json.loads((REPO / "packages" / "contracts" / "comparison.schema.json").read_text(encoding="utf-8"))
VARIANTS_SCHEMA = json.loads((REPO / "packages" / "contracts" / "variants.schema.json").read_text(encoding="utf-8"))
NO_BUSES = "районът няма данни за автобусите"
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


# --- region registration (no database) -----------------------------------------------------


@pytest.fixture
def region_folder(tmp_path, monkeypatch):
    """A prepared region folder like Meden Rudnik's, with stand-ins for the generated files.

    region_config only stores the net and trips and reads street geometry from the net,
    so the geometry is replaced by the fixture's (the real one needs `simulation.region`
    to have been run). transit.json is the real one; tests remove or break it.
    """
    storage_dir = tmp_path / "storage"
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    get_settings.cache_clear()
    folder = tmp_path / "region"
    (folder / "generated").mkdir(parents=True)
    for name in ("region.json", "interventions.json", "transit.json"):
        (folder / name).write_bytes((REGION_DIR / name).read_bytes())
    (folder / "generated" / "base.net.xml").write_text("<net/>", encoding="utf-8")
    (folder / "generated" / "trips.xml").write_text("<routes/>", encoding="utf-8")
    monkeypatch.setattr(regions, "street_geometry", lambda net: FIXTURE["streets"])
    yield folder
    get_settings.cache_clear()


def test_a_region_with_transit_json_registers_its_bus_lines(region_folder):
    _, config = regions.region_config(region_folder)
    transit = config["transit"]
    assert transit["input"] == {"role": "transit", "name": "transit.json",
                                "sha256": storage.add_input(region_folder / "transit.json")}
    assert transit["lines"] == [{"id": line["id"], "line": line["line"], "direction": line["direction"]}
                                for line in LINES]
    assert len(transit["lines"]) == 4
    # The input is stored, so a worker can download it by its hash.
    assert storage.input_path(transit["input"]["sha256"]).read_bytes() == TRANSIT_FILE.read_bytes()


def test_transit_is_kept_out_of_the_regions_inputs(region_folder):
    _, with_transit = regions.region_config(region_folder)
    (region_folder / "transit.json").unlink()
    _, without = regions.region_config(region_folder)
    assert with_transit["inputs"] == without["inputs"]  # a run without buses gets what it always had
    assert {i["role"] for i in with_transit["inputs"]} == {"net", "trips", "catalog"}


def test_a_region_without_transit_json_has_no_transit_key(region_folder):
    (region_folder / "transit.json").unlink()
    _, config = regions.region_config(region_folder)
    assert "transit" not in config


@pytest.mark.parametrize("break_it", [
    lambda raw: "{ not json",
    lambda raw: json.dumps({k: v for k, v in json.loads(raw).items() if k != "lines"}),
    lambda raw: json.dumps({**json.loads(raw), "clock_at_model_zero": "7:30"}),
])
def test_a_malformed_transit_json_fails_registration(region_folder, break_it):
    path = region_folder / "transit.json"
    path.write_text(break_it(path.read_text(encoding="utf-8")), encoding="utf-8")
    with pytest.raises(TransitError):
        regions.region_config(region_folder)


# --- the regions list and the switch ---------------------------------------------------------


@pytest.fixture
def db_buses(db):
    """The test region, registered with the real transit.json as well (db's region has none)."""
    transit = {"input": {"role": "transit", "name": "transit.json", "sha256": storage.add_input(TRANSIT_FILE)},
               "lines": [{"id": l["id"], "line": l["line"], "direction": l["direction"]} for l in LINES]}
    with db() as s:
        s.execute(text("UPDATE regions SET config = config || CAST(:t AS jsonb)"),
                  {"t": json.dumps({"transit": transit}, ensure_ascii=False)})
        s.commit()
    return db


def region_inputs(Session) -> list[dict]:
    with Session() as s:
        return s.execute(text("SELECT config FROM regions")).scalar_one()["inputs"]


def region_transit(Session) -> dict:
    with Session() as s:
        return s.execute(text("SELECT config FROM regions")).scalar_one()["transit"]


@needs_db
def test_regions_say_whether_they_have_buses(db_buses):
    [region] = logged_in().get("/api/regions").json()
    assert region["has_transit"] is True
    assert region["transit_lines"] == region_transit(db_buses)["lines"]
    assert [l["id"] for l in region["transit_lines"]] == [l["id"] for l in LINES]


@needs_db
def test_a_region_without_buses_says_so(db):
    [region] = logged_in().get("/api/regions").json()
    assert region["has_transit"] is False and region["transit_lines"] == []


def post_experiment(client, interventions=(), **body):
    scenario = client.post("/api/scenarios", json={"region": "meden-rudnik", "interventions": list(interventions)})
    assert scenario.status_code == 201, scenario.text
    return client.post("/api/experiments", json={"scenario_id": scenario.json()["id"], **body})


def claim_all(Session) -> dict[str, dict]:
    """Claim every queued job (without finishing it) and return each job's params by scenario key."""
    seen = {}
    with Session() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        while (job := queue.claim(s, worker, 60)) is not None:
            seen[job.scenario_key] = job.params
    return seen


def plan_of(Session, experiment_id) -> dict:
    with Session() as s:
        return s.execute(text("SELECT plan FROM experiments WHERE id = :e"), {"e": experiment_id}).scalar_one()


@needs_db
@pytest.mark.parametrize("body", [{}, {"with_buses": False}])
def test_without_buses_the_jobs_are_exactly_what_they_were(db_buses, body):
    """Even on a region that has buses: no transit input, no transit key in the settings."""
    response = post_experiment(logged_in(), ["C1a"], **body)
    assert response.status_code == 202, response.text
    jobs = claim_all(db_buses)
    assert list(jobs) == ["A", "B", "C"]
    for params in jobs.values():
        assert params["inputs"] == region_inputs(db_buses)  # exactly the region's inputs
        assert all(i["role"] != "transit" for i in params["inputs"])
        assert params["settings"] == {"end_s": 3600, "seed": 42}  # no "transit" key at all
    plan = plan_of(db_buses, response.json()["id"])
    assert plan["inputs"] == region_inputs(db_buses) and "transit" not in plan["settings"]


@needs_db
def test_with_buses_every_compare_job_gets_the_transit_input(db_buses):
    response = post_experiment(logged_in(), ["C1a"], with_buses=True)
    assert response.status_code == 202, response.text
    transit_input = region_transit(db_buses)["input"]
    jobs = claim_all(db_buses)
    assert list(jobs) == ["A", "B", "C"]
    for params in jobs.values():
        assert params["inputs"] == [*region_inputs(db_buses), transit_input]
        assert params["settings"] == {"end_s": 3600, "seed": 42, "transit": True}
    # The same demand in all three: identical inputs and settings.
    assert jobs["A"]["inputs"] == jobs["B"]["inputs"] == jobs["C"]["inputs"]
    # The plan records what was run, buses included.
    plan = plan_of(db_buses, response.json()["id"])
    assert plan["inputs"] == [*region_inputs(db_buses), transit_input]
    assert plan["settings"]["transit"] is True
    # The region itself is untouched: buses are a per-experiment switch.
    assert all(i["role"] != "transit" for i in region_inputs(db_buses))


@needs_db
def test_with_buses_only_the_closure_runs_a_and_b_with_buses(db_buses):
    assert post_experiment(logged_in(), with_buses=True).status_code == 202
    jobs = claim_all(db_buses)
    assert list(jobs) == ["A", "B"]
    assert all(p["settings"]["transit"] is True for p in jobs.values())


@needs_db
def test_with_buses_every_search_job_gets_the_transit_input(db_buses):
    response = post_experiment(logged_in(), kind="find_variants", with_buses=True)
    assert response.status_code == 202, response.text
    transit_input = region_transit(db_buses)["input"]
    with db_buses() as s:
        rows = s.execute(text("SELECT params FROM jobs")).scalars().all()
    assert len(rows) == 33  # A, B and 9 candidates, at 3 traffic levels
    for params in rows:
        assert params["inputs"] == [*region_inputs(db_buses), transit_input]
        assert params["settings"]["transit"] is True
        assert "demand_level" in params["settings"]  # the search's own settings are still there
    plan = plan_of(db_buses, response.json()["id"])
    assert plan["inputs"] == [*region_inputs(db_buses), transit_input]
    assert plan["simulation"]["transit"] is True


@needs_db
def test_a_search_without_buses_is_unchanged(db_buses):
    assert post_experiment(logged_in(), kind="find_variants").status_code == 202
    with db_buses() as s:
        rows = s.execute(text("SELECT params FROM jobs")).scalars().all()
    assert rows and all(p["inputs"] == region_inputs(db_buses) and "transit" not in p["settings"] for p in rows)


@needs_db
@pytest.mark.parametrize("kind", ["compare", "find_variants"])
def test_buses_on_a_region_without_them_are_refused(db, kind):
    response = post_experiment(logged_in(), kind=kind, with_buses=True)
    assert response.status_code == 422
    assert response.json()["detail"] == NO_BUSES
    with db() as s:
        assert s.execute(text("SELECT count(*) FROM experiments")).scalar_one() == 0
        assert s.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 0


# --- the comparison with buses ---------------------------------------------------------------


def bus_result(params: dict, mutate=None) -> dict:
    """A worker result with the example's made-up bus block: A has A's, B and C have B's."""
    result = worker_result(params)
    source = {s["key"]: s for s in EXAMPLE["scenarios"]}["A" if params["scenario"]["key"] == "A" else "B"]
    result["scenario"]["transit"] = copy.deepcopy(source["transit"])
    result["scenario"]["quality"] = copy.deepcopy(source["quality"])
    if mutate:
        mutate(result["scenario"], params["scenario"]["key"])
    return result


def finish_all(Session, mutate=None, with_buses=True):
    with Session() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        while (job := queue.claim(s, worker, 60)) is not None:
            result = bus_result(job.params, mutate) if with_buses else worker_result(job.params)
            queue.complete(s, job.job_id, job.attempt_id, job.lease_token, result)


def comparison_after(Session, mutate=None, with_buses=True, buses_switch=True):
    client = logged_in()
    experiment = post_experiment(client, ["C1a"], with_buses=buses_switch).json()
    finish_all(Session, mutate, with_buses)
    return client.get(f"/api/experiments/{experiment['id']}/comparison")


@needs_db
def test_a_comparison_with_buses_has_transit_for_every_pair_and_validates(db_buses):
    response = comparison_after(db_buses)
    assert response.status_code == 200, response.text
    document = response.json()
    jsonschema.validate(document, SCHEMA)
    assert [(c["base"], c["variant"]) for c in document["comparisons"]] == [("A", "B"), ("A", "C"), ("B", "C")]
    assert all(set(c["transit"]) == {l["id"] for l in LINES} for c in document["comparisons"])
    assert all(s["transit"]["lines"] for s in document["scenarios"])  # passed through as the worker sent it
    # A -> B is what simulation.transit.compare gives for the example's own pair.
    assert document["comparisons"][0]["transit"] == EXAMPLE["comparisons"][0]["transit"]
    # B and C ran the same buses, so nothing changes between them.
    assert all(v["missed_stops_change"] == 0 and v["detour_change_m"] == 0
               for v in document["comparisons"][2]["transit"].values())


@needs_db
def test_bus_counts_that_dont_add_up_are_a_problem(db_buses):
    def lose_a_bus(scenario, key):
        if key == "B":
            scenario["transit"]["lines"][0]["buses"]["arrived"] -= 1  # one bus silently gone

    response = comparison_after(db_buses, lose_a_bus)
    assert response.status_code == 500
    problems = response.json()["detail"]["problems"]
    assert any("buses counted" in p and "expected" in p for p in problems), problems


@needs_db
def test_transit_in_only_some_scenarios_is_a_problem(db_buses):
    def only_a(scenario, key):
        if key != "A":
            del scenario["transit"]

    response = comparison_after(db_buses, only_a)
    assert response.status_code == 500
    assert any("transit only in A" in p for p in response.json()["detail"]["problems"])


@needs_db
def test_different_buses_in_different_scenarios_are_a_problem(db_buses):
    def an_extra_bus(scenario, key):
        if key == "B":  # the same lines, but one more bus expected: not the same demand
            scenario["transit"]["lines"][0]["buses"]["expected"] += 1
            scenario["transit"]["lines"][0]["buses"]["missing"] += 1

    response = comparison_after(db_buses, an_extra_bus)
    assert response.status_code == 500
    assert any("different buses" in p for p in response.json()["detail"]["problems"])


@needs_db
def test_without_buses_the_comparison_has_no_transit_anywhere(db_buses):
    response = comparison_after(db_buses, with_buses=False, buses_switch=False)
    assert response.status_code == 200, response.text
    document = response.json()
    jsonschema.validate(document, SCHEMA)
    assert not any("transit" in s for s in document["scenarios"])
    assert not any("transit" in c for c in document["comparisons"])
    assert '"transit"' not in json.dumps(document)


@needs_db
def test_comparison_build_raises_the_same_problems_directly(db):
    """comparison.build itself (not only the endpoint): a bus in one scenario only is refused."""
    from types import SimpleNamespace

    region = SimpleNamespace(slug="meden-rudnik", name="x", data_level="working_model",
                             config={"streets_sha256": region_streets_sha(db)})
    results = {}
    for key in ("A", "B"):
        params = {"region": "meden-rudnik", "scenario": {"key": key, "label": key,
                  **({"closed_edges": CLOSED} if key == "B" else {})}, "inputs": []}
        results[key] = bus_result(params)
    document = comparison.build(experiment_id="e", finished_at=None, region=region, results=results)
    assert transit_problems(document) == [] and "transit" in document["comparisons"][0]
    del results["B"]["scenario"]["transit"]
    with pytest.raises(comparison.ComparisonProblem):
        comparison.build(experiment_id="e", finished_at=None, region=region, results=results)


def region_streets_sha(Session) -> str:
    with Session() as s:
        return s.execute(text("SELECT config FROM regions")).scalar_one()["streets_sha256"]


# --- Find variants: a bus that misses a stop rejects the candidate ------------------------------


def play_search(Session, bus_trouble) -> None:
    """Finish every job of a search; `bus_trouble(candidate)` is the bus quality code for its runs, or None."""
    with Session() as s:
        worker = s.execute(text("SELECT id FROM workers")).scalar_one()
        while (job := queue.claim(s, worker, 60)) is not None:
            found = job.params["search"]
            result = worker_result(job.params)
            result["demand_level"] = found["level"]
            code = bus_trouble(found["candidate"])
            if code:
                result["scenario"]["quality"] = {"passed": False, "teleports": 0,
                                                 "reasons": [{"code": code, "count": 1}]}
            queue.complete(s, job.job_id, job.attempt_id, job.lease_token, result)


@needs_db
@pytest.mark.parametrize("code", ["bus_missed_stop", "bus_incomplete"])
def test_a_candidate_whose_buses_fail_is_rejected_and_says_why(db_buses, code):
    client = logged_in()
    experiment_id = post_experiment(client, kind="find_variants", with_buses=True).json()["id"]
    play_search(db_buses, lambda name: code if name == "C2" else None)

    document = client.get(f"/api/experiments/{experiment_id}/variants").json()
    verdicts = {v["name"]: v for v in document["stage1"]}
    assert not verdicts["C2"]["valid"]
    assert code in " ".join(verdicts["C2"]["why_invalid"])
    assert {r["candidate"] for r in document["runs"] if code in r["reasons"]} == {"C2"}
    assert "C2" not in [f["name"] for f in document["finalists"]]  # never recommended
    assert verdicts["C1a"]["valid"]  # the others are judged as before


@needs_db
def test_a_search_document_with_a_bus_rejection_matches_the_variants_schema(db_buses):
    client = logged_in()
    experiment_id = post_experiment(client, kind="find_variants", with_buses=True).json()["id"]
    play_search(db_buses, lambda name: "bus_missed_stop" if name == "C2" else None)
    jsonschema.validate(client.get(f"/api/experiments/{experiment_id}/variants").json(), VARIANTS_SCHEMA)


def test_judge_rejects_a_run_with_a_missed_stop():
    """The same rule without the queue: simulation.variants.judge on summaries from scenario entries."""
    from simulation.variants import BASE, Candidate, RunSummary, judge

    def entry(code=None):
        group = {"mean_time_s": 100.0, "p90_time_s": 150.0}
        reasons = [{"code": code, "count": 1}] if code else []
        return {"groups": {"all": group}, "quality": {"passed": not code, "teleports": 0, "reasons": reasons}}

    candidate = Candidate(("C2",))
    runs = [RunSummary.from_contract(BASE, 1.0, 42, entry()),
            RunSummary.from_contract("C2", 1.0, 42, entry("bus_missed_stop"))]
    [verdict] = judge([candidate], runs, (1.0,), (42,))
    assert not verdict.valid and "bus_missed_stop" in " ".join(verdict.why_invalid)


def test_the_experiment_says_whether_it_ran_with_buses(db_buses):
    # The site labels a run „с автобуси“ from this flag, before any comparison loads.
    client = logged_in()
    scenario = client.post("/api/scenarios", json={"region": "meden-rudnik"}).json()
    on = client.post("/api/experiments", json={"scenario_id": scenario["id"], "with_buses": True}).json()
    off = client.post("/api/experiments", json={"scenario_id": scenario["id"]}).json()
    search = client.post("/api/experiments", json={"scenario_id": scenario["id"], "kind": "find_variants",
                                                   "with_buses": True}).json()
    assert (on["with_buses"], off["with_buses"], search["with_buses"]) == (True, False, True)
