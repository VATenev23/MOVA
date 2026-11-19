"""Issue #15, done when: a worker processes queued jobs end to end against the API.

The real API runs in uvicorn on the test database; the worker talks to it over
HTTP exactly as on a second computer. The network is the two-routes Stage 0
fixture, so it runs in seconds.
"""

import hashlib
import json

import pytest

from conftest import REPO, SUMO, needs_api
from mova_worker.cli import main as worker_main

pytestmark = needs_api
FIXTURE = REPO / "data" / "fixtures" / "two-routes"


@pytest.fixture
def two_routes(api, tmp_path):
    api.reset()
    SUMO.run("netconvert", ["--node-files", "network.nod.xml", "--edge-files", "network.edg.xml",
                            "--output-file", str(tmp_path / "base.net.xml")], cwd=FIXTURE)
    return {"net": tmp_path / "base.net.xml", "trips": FIXTURE / "trips.xml"}


def run_worker(api, monkeypatch, tmp_path, token):
    monkeypatch.setenv("MOVA_WORKER_TOKEN", token)
    return worker_main(["--api", api.url, "--until-empty", "--work-dir", str(tmp_path / "worker")])


def test_worker_runs_a_and_b_and_the_experiment_succeeds(api, two_routes, monkeypatch, tmp_path):
    token = api.worker_token()
    experiment, (job_a, job_b) = api.enqueue(
        [{"key": "A", "label": "baseline"}, {"key": "B", "label": "main_a closed", "closed_edges": ["main_a"]}],
        two_routes, {"end_s": 1800, "seed": 42},
    )
    assert run_worker(api, monkeypatch, tmp_path, token) == 0

    a, b = api.job(job_a), api.job(job_b)
    assert (a.status, b.status) == ("succeeded", "succeeded")
    assert api.experiment_status(experiment) == "succeeded"
    for row in (a, b):
        groups = row.result["scenario"]["groups"]["all"]
        counted = sum(groups[k] for k in ("arrived", "running", "not_departed", "unroutable", "missing"))
        assert counted == groups["expected"]  # every trip accounted for
        assert row.result["engine_version"].startswith("Eclipse SUMO")
    assert a.result["scenario"]["groups"]["all"]["expected"] == b.result["scenario"]["groups"]["all"]["expected"]
    assert b.result["scenario"]["closed_edges"] == ["main_a"]
    assert "main_a" not in b.result["edges"] and a.result["edges"]["main_a"]["vehicles"] > 0

    # The results the API accepted are the files the worker uploaded, byte for byte.
    artifacts = {x["name"]: x for x in b.result["artifacts"]}
    assert {"result.json", "trips.csv", "tripinfo.xml", "tools.log"} <= set(artifacts)
    stored = api.storage / "attempts" / str(b.attempt_id) / "trips.csv"
    assert hashlib.sha256(stored.read_bytes()).hexdigest() == artifacts["trips.csv"]["sha256"]


def test_a_changed_input_fails_the_job_instead_of_running(api, two_routes, monkeypatch, tmp_path):
    token = api.worker_token()
    experiment, (job,) = api.enqueue([{"key": "A", "label": "baseline"}], two_routes, {"end_s": 1800})
    stored = api.storage / "inputs" / hashlib.sha256(two_routes["trips"].read_bytes()).hexdigest()
    original = stored.read_bytes()
    stored.write_bytes(original.replace(b'depart="0', b'depart="1', 1))  # someone edits the file on disk
    try:
        assert run_worker(api, monkeypatch, tmp_path, token) == 0
    finally:
        stored.write_bytes(original)

    row = api.job(job)
    assert (row.status, row.error_code, row.result) == ("failed", "input_hash_mismatch", None)
    assert "trips.xml" in row.error_message
    assert api.experiment_status(experiment) == "failed"


def test_closing_an_edge_that_is_not_there_fails_the_job(api, two_routes, monkeypatch, tmp_path):
    # netconvert would ignore the unknown id and run B with nothing closed.
    token = api.worker_token()
    _, (job,) = api.enqueue([{"key": "B", "label": "typo", "closed_edges": ["main_aa"]}],
                            two_routes, {"end_s": 1800})
    assert run_worker(api, monkeypatch, tmp_path, token) == 0
    row = api.job(job)
    assert (row.status, row.error_code) == ("failed", "invalid_scenario")
    assert "main_aa" in row.error_message


def test_a_sumo_error_is_reported_with_its_output(api, two_routes, monkeypatch, tmp_path):
    token = api.worker_token()
    broken = tmp_path / "trips.xml"
    broken.write_text("<routes><trip id='t1' depart='0' from='main_a' to='nowhere'", encoding="utf-8")
    _, (job,) = api.enqueue([{"key": "A", "label": "broken trips"}],
                            {**two_routes, "trips": broken}, {"end_s": 1800})
    assert run_worker(api, monkeypatch, tmp_path, token) == 0
    row = api.job(job)
    assert row.status == "failed"
    assert row.error_code.startswith(("duarouter_exit", "worker_error")), row.error_code
    assert row.error_message


def test_worker_without_a_token_refuses_to_start(api, monkeypatch, tmp_path):
    monkeypatch.delenv("MOVA_WORKER_TOKEN", raising=False)
    assert worker_main(["--api", api.url, "--until-empty", "--work-dir", str(tmp_path)]) == 2


def test_worker_with_a_wrong_token_stops(api, monkeypatch, tmp_path, capsys):
    api.reset()
    # Not only with --until-empty: a rejected token never starts working by waiting.
    monkeypatch.setenv("MOVA_WORKER_TOKEN", "not-a-token")
    assert worker_main(["--api", api.url, "--work-dir", str(tmp_path / "worker")]) == 2
    assert "refused the worker token" in capsys.readouterr().err
