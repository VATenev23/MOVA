"""Buses in the worker (decision 0005): the switch in job.run and what a bus run reports.

Part 1 runs the real Meden Rudnik network with the bus lines through the API and the
worker (like test_meden_rudnik.py). That needs the generated network from
`python -m simulation.region`, which is not committed: in a git worktree it is taken
from the main checkout. Part 2 uses the two-routes toy fixture and needs no region.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import sumolib

from conftest import REPO, SUMO
from mova_worker.cli import main as worker_main
from mova_worker.job import ARTIFACTS, run
from simulation.netlookup import edges_of_way

REGION = REPO / "data" / "regions" / "meden-rudnik"
TOY = REPO / "data" / "fixtures" / "two-routes"
LINES, EXPECTED_BUSES = 4, 18  # lines 9 and Б12, both directions; the timetable inside the first hour


def generated_dir():
    """The region's generated/ folder here, or in the main checkout when this is a worktree."""
    candidates = [REGION / "generated"]
    try:
        common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, check=True).stdout.strip()
        candidates.append(Path(common).parent / "data" / "regions" / "meden-rudnik" / "generated")
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return next((c for c in candidates if (c / "base.net.xml").exists() and (c / "trips.xml").exists()), None)


GENERATED = generated_dir()
needs_region = pytest.mark.skipif(GENERATED is None, reason="region not built locally")


# --- Part 1: Meden Rudnik with buses, through the API and the worker -----------------------------


@pytest.mark.parametrize("with_buses", [True, False])
@needs_region
def test_meden_rudnik_with_and_without_buses(api, with_buses, monkeypatch, tmp_path):
    api.reset()  # (the api fixture skips without a database or SUMO)
    region = json.loads((REGION / "region.json").read_text(encoding="utf-8"))
    net = GENERATED / "base.net.xml"
    closed = edges_of_way(sumolib.net.readNet(str(net)), region["closure"]["osm_way"])
    inputs = {"net": net, "trips": GENERATED / "trips.xml", "catalog": REGION / "interventions.json"}
    settings = {"end_s": region["simulation"]["end_s"], "seed": region["simulation"]["seed"]}
    if with_buses:
        inputs["transit"] = REGION / "transit.json"
        settings["transit"] = True
    experiment, (job_a, job_b) = api.enqueue(
        [{"key": "A", "label": "baseline"}, {"key": "B", "label": "closed", "closed_edges": closed}],
        inputs, settings)
    monkeypatch.setenv("MOVA_WORKER_TOKEN", api.worker_token())
    assert worker_main(["--api", api.url, "--until-empty", "--work-dir", str(tmp_path)]) == 0
    assert api.experiment_status(experiment) == "succeeded"

    for job_id in (job_a, job_b):
        result = api.job(job_id).result
        scenario = result["scenario"]
        names = {a["name"] for a in result["artifacts"]}
        if not with_buses:
            # The switch is off: no bus key, no bus files, no bus quality reasons.
            assert "transit" not in scenario
            assert not {"busstops.add.xml", "buses.trips.xml"} & names
            assert not any(r["code"].startswith("bus_") for r in scenario["quality"]["reasons"])
            continue
        transit = scenario["transit"]
        assert len(transit["lines"]) == LINES
        assert sum(line["buses"]["expected"] for line in transit["lines"]) == EXPECTED_BUSES
        for line in transit["lines"]:  # every bus accounted for, like every car
            b = line["buses"]
            assert b["arrived"] + b["running"] + b["not_departed"] + b["unroutable"] + b["missing"] == b["expected"]
            assert line["missed_stops"] == sum(1 for s in line["stops"] if not s["served"])
        assert {"busstops.add.xml", "buses.trips.xml"} <= names  # uploaded, so they can be inspected
        assert result["input_hashes"]["transit.json"]  # the bus timetable is part of what ran
    if with_buses:
        a, b = (api.job(j).result["scenario"]["transit"] for j in (job_a, job_b))
        # The same buses in A and B (only the road changes).
        assert [(l["id"], l["buses"]["expected"]) for l in a["lines"]] == [(l["id"], l["buses"]["expected"]) for l in b["lines"]]
        # A bus problem would also show in the scenario's quality, never be hidden.
        quality = api.job(job_b).result["scenario"]["quality"]
        missed = sum(l["missed_stops"] for l in b["lines"])
        assert (not missed) or any(r["code"] == "bus_missed_stop" and r["count"] == missed for r in quality["reasons"])


# --- Part 2: the switch itself, on the toy network -----------------------------------------------


@pytest.fixture
def toy_inputs(tmp_path):
    folder = tmp_path / "job" / "inputs"
    folder.mkdir(parents=True)
    for f in ("network.nod.xml", "network.edg.xml", "trips.xml"):
        shutil.copyfile(TOY / f, folder / f)
    SUMO.run("netconvert", ["--node-files", "network.nod.xml", "--edge-files", "network.edg.xml",
                            "--output-file", "base.net.xml"], cwd=folder)
    return {"net": folder / "base.net.xml", "trips": folder / "trips.xml"}


def toy_job(**settings) -> dict:
    return {"job_id": "j1", "attempt_id": "a1",
            "params": {"region": "two-routes", "scenario": {"key": "A"}, "settings": {"end_s": 1800, **settings}}}


@pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")
def test_without_the_switch_the_result_has_no_transit(toy_inputs, tmp_path):
    result, out_dir = run(toy_job(), toy_inputs, tmp_path / "job" / "run", SUMO)
    assert "transit" not in result["scenario"]
    assert not (out_dir / "busstops.add.xml").exists() and not (out_dir / "buses.trips.xml").exists()


@pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")
def test_a_transit_input_is_ignored_unless_the_job_asks_for_buses(toy_inputs, tmp_path):
    """The switch is settings.transit, not the presence of a file: a stray input changes nothing."""
    inputs = {**toy_inputs, "transit": REGION / "transit.json"}
    result, out_dir = run(toy_job(), inputs, tmp_path / "job" / "run", SUMO)
    assert "transit" not in result["scenario"]
    assert not (out_dir / "buses.trips.xml").exists()


@pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")
def test_buses_asked_for_without_a_transit_input_is_an_invalid_scenario(toy_inputs, tmp_path):
    from simulation.pipeline import ScenarioError

    with pytest.raises(ScenarioError, match="transit"):
        run(toy_job(transit=True), toy_inputs, tmp_path / "job" / "run", SUMO)


@pytest.fixture
def toy_api(api):
    api.reset()
    return api


def test_the_job_fails_with_invalid_scenario_when_the_transit_input_is_missing(toy_api, toy_inputs, monkeypatch, tmp_path):
    experiment, (job,) = toy_api.enqueue([{"key": "A", "label": "baseline"}], toy_inputs,
                                         {"end_s": 1800, "seed": 42, "transit": True})
    monkeypatch.setenv("MOVA_WORKER_TOKEN", toy_api.worker_token())
    worker_main(["--api", toy_api.url, "--until-empty", "--work-dir", str(tmp_path / "worker")])
    row = toy_api.job(job)
    assert row.status == "failed" and row.error_code == "invalid_scenario"
    assert toy_api.experiment_status(experiment) == "failed"


def test_a_malformed_transit_json_fails_the_job_with_transit_error(toy_api, toy_inputs, monkeypatch, tmp_path):
    bad = tmp_path / "transit.json"
    bad.write_text("{ not json", encoding="utf-8")
    _, (job,) = toy_api.enqueue([{"key": "A", "label": "baseline"}], {**toy_inputs, "transit": bad},
                                {"end_s": 1800, "seed": 42, "transit": True})
    monkeypatch.setenv("MOVA_WORKER_TOKEN", toy_api.worker_token())
    worker_main(["--api", toy_api.url, "--until-empty", "--work-dir", str(tmp_path / "worker")])
    row = toy_api.job(job)
    assert row.status == "failed" and row.error_code == "transit_error"


def test_the_bus_files_are_artifacts():
    assert {"busstops.add.xml", "buses.trips.xml"} <= set(ARTIFACTS)
