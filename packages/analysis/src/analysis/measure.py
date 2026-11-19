"""The three measurements of brief §20, on this machine, with the real API and real workers.

    python -m analysis.measure --out docs/validation/measurements/2026-11-19

Needs DATABASE_URL (a database where `python -m mova_api.regions add` already
registered the region), STORAGE_DIR and SUMO. It starts its own API on a free
port and its own worker processes, so nothing else may be running workers
against that database. It creates a throwaway planner account and worker
tokens (random, never printed or saved).

1. speed-up:  the same "Find variants" search (a fixed set of jobs) with 1, 2
              and 4 workers, repeated. Wall time is the database's clock from
              creating the experiment to its last job, so queueing, file
              transfer and polling are included. T1 / Tn is reported, not
              promised.
2. failure:   2 workers on the search; one is killed (SIGKILL) while it holds
              a job. The events come from job_attempts. Checked: every job is
              accepted exactly once, and the final result equals the result of
              a run without the failure.
3. quality:   the search result (candidates, budget, valid / invalid, scores
              against B), next to what a naive choice would have picked.

Every raw number goes to --out as JSON; worker logs go to runs/measurements/.
macOS or Linux only (process groups for killing a worker with its SUMO runs).
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import platform
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from .stats import acceptance_problems, naive_choices, seconds, speedup, summary

REPO = Path(__file__).resolve().parents[4]
REGION = "meden-rudnik"
POLL_S = 0.5  # how often idle workers ask for a job, and how often we ask for the status


# --- processes ---------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_api(port: int, log: Path) -> subprocess.Popen:
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "mova_api.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=REPO / "apps" / "api", stdout=log.open("w"), stderr=subprocess.STDOUT, start_new_session=True,
    )
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
            return proc
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"the API didn't start, see {log}")


def start_worker(api: str, token: str, name: str, logs: Path) -> subprocess.Popen:
    work_dir = logs / f"work-{name}"
    return subprocess.Popen(
        [sys.executable, "-m", "mova_worker", "--api", api, "--work-dir", str(work_dir), "--poll-s", str(POLL_S)],
        env={**os.environ, "MOVA_WORKER_TOKEN": token},
        stdout=(logs / f"{name}.log").open("a"), stderr=subprocess.STDOUT, start_new_session=True,
    )


def kill(proc: subprocess.Popen) -> None:
    """SIGKILL the worker and its SUMO subprocesses: no goodbye, like a laptop that dies."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def stop(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        kill(proc)


# --- the API, as the web app uses it ------------------------------------------

class Api:
    def __init__(self, base: str):
        self.base = base
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def call(self, method: str, path: str, body: dict | None = None):
        headers = {"Content-Type": "application/json"}
        csrf = next((c.value for c in self.cookies if c.name == "mova_csrf"), None)
        if method == "POST" and csrf:
            headers["X-CSRF-Token"] = csrf
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        with self.opener.open(request, timeout=60) as response:
            return json.loads(response.read() or b"null")

    def start_search(self) -> str:
        scenario = self.call("POST", "/api/scenarios", {"region": REGION, "interventions": []})
        return self.call("POST", "/api/experiments", {"scenario_id": scenario["id"], "kind": "find_variants"})["id"]

    def wait(self, experiment_id: str, timeout_s: float = 1800) -> dict:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            experiment = self.call("GET", f"/api/experiments/{experiment_id}")
            if experiment["status"] in ("succeeded", "failed", "cancelled"):
                return experiment
            time.sleep(POLL_S)
        raise TimeoutError(f"experiment {experiment_id} didn't finish in {timeout_s} s")


# --- the database: timestamps and results ---------------------------------------

class Db:
    def __init__(self, url: str):
        self.engine = create_engine(url)

    def rows(self, sql: str, **params) -> list[dict]:
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(text(sql), params)]

    def now(self) -> datetime:
        return self.rows("SELECT now() AS t")[0]["t"]

    def experiment(self, experiment_id: str) -> dict:
        return self.rows("SELECT id, status, created_at, finished_at FROM experiments WHERE id = :e",
                         e=experiment_id)[0]

    def jobs(self, experiment_id: str) -> list[dict]:
        return self.rows("""
            SELECT id, status, attempts, attempt_id, params->'search' AS search,
                   (result->>'attempt_id')::uuid AS result_attempt_id,
                   (result->'scenario'->'groups'->'all'->>'mean_time_s')::float AS mean_time_s,
                   (result->'scenario'->'quality'->>'passed')::bool AS passed,
                   result->'scenario'->'quality'->'reasons' AS reasons
            FROM jobs WHERE experiment_id = :e ORDER BY created_at
        """, e=experiment_id)

    def attempts(self, experiment_id: str) -> list[dict]:
        return self.rows("""
            SELECT a.job_id, a.id, a.number, a.outcome, a.error_code, a.claimed_at, a.finished_at, w.name AS worker
            FROM job_attempts a JOIN jobs j ON j.id = a.job_id JOIN workers w ON w.id = a.worker_id
            WHERE j.experiment_id = :e ORDER BY a.claimed_at
        """, e=experiment_id)


def fingerprint(jobs: list[dict]) -> list[tuple]:
    """What the search computed, without ids or times: equal for two correct runs (fixed seeds)."""
    return sorted(
        (j["search"]["candidate"], j["search"]["level"], j["search"]["seed"], j["status"], j["passed"],
         None if j["mean_time_s"] is None else round(j["mean_time_s"], 6))
        for j in jobs
    )


# --- the measurements ------------------------------------------------------------

def run_search(api: Api, db: Db, workers: list[subprocess.Popen]) -> dict:
    time.sleep(2 * POLL_S + 1)  # every worker is up and polling before the jobs exist
    experiment_id = api.start_search()
    api.wait(experiment_id)
    experiment = db.experiment(experiment_id)
    jobs, attempts = db.jobs(experiment_id), db.attempts(experiment_id)
    per_worker: dict[str, dict] = {}
    for a in attempts:
        w = per_worker.setdefault(a["worker"], {"jobs": 0, "busy_s": 0.0})
        w["jobs"] += 1
        if a["finished_at"]:
            w["busy_s"] += seconds(a["claimed_at"], a["finished_at"])
    return {
        "experiment_id": str(experiment_id),
        "status": experiment["status"],
        "jobs": len(jobs),
        "wall_s": seconds(experiment["created_at"], experiment["finished_at"]),
        "per_worker": per_worker,
        "acceptance_problems": acceptance_problems(
            [{"job_id": a["job_id"], "outcome": a["outcome"]} for a in attempts],
            [{"id": j["id"], "status": j["status"], "attempt_id": j["attempt_id"],
              "result_attempt_id": j["result_attempt_id"]} for j in jobs]),
        "fingerprint": fingerprint(jobs),
    }


def measure_speedup(api, db, tokens, logs, counts, repeats) -> dict:
    runs = []
    for rep in range(1, repeats + 1):
        for n in counts:  # interleaved, so a slow minute on the machine hits every count alike
            workers = [start_worker(api.base, tokens[i], f"w{i + 1}", logs) for i in range(n)]
            try:
                result = run_search(api, db, workers)
            finally:
                for w in workers:
                    stop(w)
            print(f"  {n} worker(s), repeat {rep}: {result['wall_s']:.1f} s, {result['jobs']} jobs, "
                  f"split {[v['jobs'] for v in result['per_worker'].values()]}")
            runs.append({"workers": n, "repeat": rep, **result})
    walls = {n: [r["wall_s"] for r in runs if r["workers"] == n] for n in counts}
    reference = runs[0]["fingerprint"]
    return {
        "runs": [{k: v for k, v in r.items() if k != "fingerprint"} for r in runs],
        "wall_s": {str(n): summary(v) for n, v in walls.items()},
        "speedup_vs_1": {str(n): speedup(walls[1], walls[n]) for n in counts if n != 1},
        "same_result_in_every_run": all(r["fingerprint"] == reference for r in runs),
        "acceptance_problems": sum((r["acceptance_problems"] for r in runs), []),
    }, reference


def measure_failure(api, db, tokens, names, logs, reference) -> dict:
    victim = start_worker(api.base, tokens[0], "w1", logs)
    survivor = start_worker(api.base, tokens[1], "w2", logs)
    killed_at = None
    try:
        time.sleep(2 * POLL_S + 1)
        experiment_id = api.start_search()
        # Wait until the victim holds a job it has been working on for a moment, then kill it.
        victim_name = names[0]
        while killed_at is None:
            held = db.rows("""
                SELECT j.id FROM jobs j JOIN workers w ON w.id = j.worker_id
                WHERE j.experiment_id = :e AND j.status = 'running' AND w.name = :w
                  AND j.claimed_at < now() - interval '0.3 seconds'
            """, e=experiment_id, w=victim_name)
            if held:
                kill(victim)
                killed_at = db.now()
                killed_job = held[0]["id"]
            else:
                time.sleep(0.05)
        print(f"  killed {victim_name} while it held job {killed_job}")
        api.wait(experiment_id)
    finally:
        stop(survivor)
        if victim.poll() is None:
            kill(victim)

    experiment = db.experiment(experiment_id)
    jobs, attempts = db.jobs(experiment_id), db.attempts(experiment_id)
    timeline = [a for a in attempts if a["job_id"] == killed_job]
    lost, retry = timeline[0], timeline[-1]
    return {
        "experiment_id": str(experiment_id),
        "status": experiment["status"],
        "jobs": len(jobs),
        "wall_s": seconds(experiment["created_at"], experiment["finished_at"]),
        "killed_worker": victim_name,
        "killed_job": str(killed_job),
        "killed_at": killed_at.isoformat(),
        "killed_job_attempts": [
            {"number": a["number"], "worker": a["worker"], "outcome": a["outcome"],
             "claimed_at": a["claimed_at"].isoformat(),
             "finished_at": a["finished_at"].isoformat() if a["finished_at"] else None}
            for a in timeline
        ],
        "recovery": {
            "kill_to_requeue_s": seconds(killed_at, lost["finished_at"]),  # the sweep ends the lost attempt
            "requeue_to_reclaim_s": seconds(lost["finished_at"], retry["claimed_at"]),
            "kill_to_done_s": seconds(killed_at, retry["finished_at"]),
        },
        "attempts_total": len(attempts),
        "attempt_outcomes": {o: sum(a["outcome"] == o for a in attempts)
                             for o in ("succeeded", "failed", "lease_expired", "running")},
        "acceptance_problems": acceptance_problems(
            [{"job_id": a["job_id"], "outcome": a["outcome"]} for a in attempts],
            [{"id": j["id"], "status": j["status"], "attempt_id": j["attempt_id"],
              "result_attempt_id": j["result_attempt_id"]} for j in jobs]),
        "same_result_as_without_failure": fingerprint(jobs) == reference,
    }


def measure_quality(api: Api, db: Db, experiment_id: str) -> dict:
    """The search's own verdicts, next to what simpler methods would pick from the same runs (nothing rerun)."""
    document = api.call("GET", f"/api/experiments/{experiment_id}/variants")
    return {
        "experiment_id": experiment_id,
        "budget": {"simulations": len(document["runs"]), "wall_time_s": document.get("wall_time_s")},
        "naive_choices_per_level": naive_choices(document),
        "variants_document": document,
    }


def machine() -> dict:
    def sh(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    from simulation.sumo import Sumo

    return {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "machine_model": sh("sysctl", "-n", "hw.model"),
        "cpu": sh("sysctl", "-n", "machdep.cpu.brand_string") or platform.processor(),
        "logical_cpus": os.cpu_count(),
        "performance_cores": sh("sysctl", "-n", "hw.perflevel0.physicalcpu"),
        "efficiency_cores": sh("sysctl", "-n", "hw.perflevel1.physicalcpu"),
        "memory_bytes": sh("sysctl", "-n", "hw.memsize"),
        "python": platform.python_version(),
        "sumo": Sumo.find().version(),
        "application_revision": sh("git", "-C", str(REPO), "rev-parse", "HEAD"),
        "workers_and_api": "all on this one machine (a second machine is #24)",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="folder for the JSON results")
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args(argv)
    if os.name == "nt":
        print("macOS or Linux only: killing a worker with its SUMO processes needs process groups.",
              file=sys.stderr)
        return 2
    if not os.environ.get("DATABASE_URL"):
        print("Set DATABASE_URL (and STORAGE_DIR) like for the API.", file=sys.stderr)
        return 2

    from mova_api import users, workers  # the API's own account and token commands

    args.out.mkdir(parents=True, exist_ok=True)
    logs = REPO / "runs" / "measurements" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    logs.mkdir(parents=True)
    tag = secrets.token_hex(3)
    email, password = f"measure-{tag}@mova.test", secrets.token_urlsafe(18)
    users.add(email, "planner", password)
    names = [f"measure-{tag}-w{i}" for i in range(1, max(args.workers) + 1)]
    tokens = [workers.add(name) for name in names]

    port = free_port()
    api_proc = start_api(port, logs / "api.log")
    db = Db(os.environ["DATABASE_URL"])
    try:
        api = Api(f"http://127.0.0.1:{port}")
        api.call("POST", "/api/auth/login", {"email": email, "password": password})
        (args.out / "machine.json").write_text(json.dumps(machine(), indent=2) + "\n")

        print("Warm-up (fills every worker's input cache; not measured) ...")
        warm = [start_worker(api.base, tokens[i], f"w{i + 1}", logs) for i in range(max(args.workers))]
        try:
            warm_up = run_search(api, db, warm)
        finally:
            for w in warm:
                stop(w)
        print(f"  {warm_up['wall_s']:.1f} s")

        print("1/3 speed-up ...")
        speed, reference = measure_speedup(api, db, tokens, logs, args.workers, args.repeats)
        _write(args.out / "speedup.json", speed)

        print("2/3 failure ...")
        _write(args.out / "failure.json", measure_failure(api, db, tokens, names, logs, reference))

        print("3/3 quality ...")
        _write(args.out / "quality.json", measure_quality(api, db, speed["runs"][-1]["experiment_id"]))
    finally:
        stop(api_proc)
    print(f"Results in {args.out}, logs in {logs}")
    return 0


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
