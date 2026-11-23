"""Gate 3 (PLAN.md): kill a worker mid-job, and the job finishes on the other one,
accepted exactly once (brief §12.3, issue #23).

The "killed" worker claims a job over HTTP and then goes silent, exactly what
the API sees when a laptop dies or loses the network: no heartbeat, no
result. The live API runs with a 3 s lease here (conftest.py).
"""

import time

import pytest

from conftest import REPO, SUMO, needs_api
from mova_worker.cli import main as worker_main
from mova_worker.client import ApiClient, ApiConflict

pytestmark = needs_api
FIXTURE = REPO / "data" / "fixtures" / "two-routes"
LEASE_S = 3


@pytest.fixture
def two_routes(api, tmp_path):
    api.reset()
    SUMO.run("netconvert", ["--node-files", "network.nod.xml", "--edge-files", "network.edg.xml",
                            "--output-file", str(tmp_path / "base.net.xml")], cwd=FIXTURE)
    return {"net": tmp_path / "base.net.xml", "trips": FIXTURE / "trips.xml"}


def test_a_dead_workers_job_finishes_on_another_worker_exactly_once(api, two_routes, monkeypatch, tmp_path):
    dead = ApiClient(api.url, api.worker_token("dies-mid-job"))
    alive_token = api.worker_token("takes-over")
    experiment, (job_id,) = api.enqueue([{"key": "A", "label": "baseline"}], two_routes, {"end_s": 1800})

    lost = dead.claim("Eclipse SUMO sumo 1.28.0")  # ... and then the worker dies
    assert lost["job_id"] == job_id

    monkeypatch.setenv("MOVA_WORKER_TOKEN", alive_token)
    run = ["--api", api.url, "--until-empty", "--work-dir", str(tmp_path / "alive")]
    assert worker_main(run) == 0  # the lease is still live: the job isn't taken away
    assert api.job(job_id).status == "running"

    time.sleep(LEASE_S + 0.5)
    assert worker_main(run) == 0  # now the lease has run out: the other worker takes it

    row = api.job(job_id)
    assert (row.status, row.attempts) == ("succeeded", 2)
    assert row.result["attempt_id"] == str(row.attempt_id)  # the result is from the new attempt
    assert api.attempts(job_id) == [(1, "lease_expired", "dies-mid-job"), (2, "succeeded", "takes-over")]
    assert api.experiment_status(experiment) == "succeeded"

    # The dead worker comes back and reports late: refused, nothing changes.
    with pytest.raises(ApiConflict) as late:
        dead.complete(lost, {"from": "the dead worker"})
    assert late.value.reason == "not_current_attempt"
    assert api.job(job_id).result["attempt_id"] == str(row.attempt_id)


def test_a_job_whose_workers_keep_dying_fails_after_three_attempts(api, two_routes):
    dead = ApiClient(api.url, api.worker_token("keeps-dying"))
    experiment, (job_id,) = api.enqueue([{"key": "A", "label": "baseline"}], two_routes, {"end_s": 1800})
    for attempt in (1, 2, 3):
        assert dead.claim("x")["attempt"] == attempt
        time.sleep(LEASE_S + 0.5)
    assert dead.claim("x") is None  # swept: failed, not queued again

    row = api.job(job_id)
    assert (row.status, row.error_code, row.attempts) == ("failed", "lease_expired", 3)
    assert api.experiment_status(experiment) == "failed"


def test_a_long_job_keeps_its_lease_with_heartbeats(api, two_routes, monkeypatch, tmp_path):
    # Longer than the 3 s lease: the heartbeat thread must keep it alive.
    import mova_worker.job as job_module

    real_run = job_module.run

    def slow_run(*args, **kwargs):
        time.sleep(LEASE_S * 2)
        return real_run(*args, **kwargs)

    monkeypatch.setattr(job_module, "run", slow_run)
    monkeypatch.setenv("MOVA_WORKER_TOKEN", api.worker_token("slow"))
    _, (job_id,) = api.enqueue([{"key": "A", "label": "baseline"}], two_routes, {"end_s": 1800})
    assert worker_main(["--api", api.url, "--until-empty", "--work-dir", str(tmp_path)]) == 0
    row = api.job(job_id)
    assert (row.status, row.attempts) == ("succeeded", 1)
    assert api.attempts(job_id) == [(1, "succeeded", "slow")]


@pytest.mark.skipif(__import__("os").name == "nt", reason="the stand-in SUMO tool is a POSIX script")
def test_cancel_kills_sumo_and_the_worker_reports_nothing(api, two_routes, monkeypatch, tmp_path):
    """Brief §12.3: cancelling stops new work, and the running worker stops its SUMO at the next heartbeat."""
    import sys
    import threading

    from sqlalchemy.orm import Session

    import mova_worker.job as job_module
    from mova_api import queue
    from simulation.sumo import Sumo

    # A stand-in SUMO whose run would take 30 s, killed through the real Sumo.run stop path.
    slow = tmp_path / "slow-sumo"
    (slow / "bin").mkdir(parents=True)
    (slow / "bin" / "sumo").write_text(f"#!{sys.executable}\nimport time; time.sleep(30)\n")
    (slow / "bin" / "sumo").chmod(0o755)

    def slow_run(job, inputs, out_dir, sumo):
        Sumo(slow, stop=sumo.stop).run("sumo", [])
        raise AssertionError("the run should have been stopped")

    monkeypatch.setattr(job_module, "run", slow_run)
    monkeypatch.setenv("MOVA_WORKER_TOKEN", api.worker_token("gets-cancelled"))
    experiment, (job_id,) = api.enqueue([{"key": "A", "label": "baseline"}], two_routes, {"end_s": 1800})

    exit_code = []
    worker = threading.Thread(target=lambda: exit_code.append(
        worker_main(["--api", api.url, "--until-empty", "--work-dir", str(tmp_path / "w")])))
    worker.start()
    for _ in range(100):
        if api.job(job_id).status == "running":
            break
        time.sleep(0.1)
    started = time.monotonic()
    with Session(api.engine) as s:
        queue.cancel_experiment(s, experiment)
    worker.join(timeout=15)

    assert not worker.is_alive() and exit_code == [0]
    assert time.monotonic() - started < 6  # heartbeat (1 s here) + stop check, not the 30 s run
    row = api.job(job_id)
    assert (row.status, row.result) == ("cancelled", None)
    assert api.attempts(job_id) == [(1, "cancelled", "gets-cancelled")]
    assert api.experiment_status(experiment) == "cancelled"
