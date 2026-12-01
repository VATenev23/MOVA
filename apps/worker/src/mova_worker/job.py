"""Process one claimed job: inputs -> SUMO -> results (brief §12.1, §12.4).

The job's params say what to run. The worker never takes a command, a path
or a URL from them, only file hashes, edge ids and catalog codes:

    {
      "region": "meden-rudnik",
      "scenario": {"key": "C", "label": "...", "closed_edges": ["332219043"], "interventions": ["C1a"]},
      "settings": {"end_s": 3600, "seed": 42, "demand_level": 1.0},   # demand_level: Find variants (0.8 / 1.0 / 1.2)
      "inputs": [
        {"role": "net", "name": "base.net.xml", "sha256": "..."},
        {"role": "trips", "name": "trips.xml", "sha256": "..."},
        {"role": "catalog", "name": "interventions.json", "sha256": "..."}   # only with interventions
      ]
    }

Every input is checked against its SHA-256 before use. While SUMO runs, a
heartbeat thread keeps the lease. If the API says the attempt is no longer
current (lease lost, job cancelled), the worker doesn't report anything.
"""

from __future__ import annotations

import hashlib
import shutil
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path

import sumolib

from simulation.access import AccessCutError
from simulation.contract import read_edgedata, scenario_entry
from simulation.emissions import EMISSIONS_EDGEDATA
from simulation.interventions import InterventionError, load_catalog
from simulation.pipeline import (
    EDGEDATA,
    NetworkSource,
    Scenario,
    ScenarioError,
    SimulationSettings,
    run_scenario,
    write_json,
)
from simulation.stage0 import _git_revision
from simulation.sumo import Sumo, SumoStopped, SumoToolError
from simulation.transit import STOPS_FILE as TRANSIT_STOPS, TRIPS_FILE as TRANSIT_TRIPS, TransitError
from simulation.variants import scale_trips

from .client import ApiClient, ApiConflict, ApiError

RESULT_SCHEMA_VERSION = 1
# Result files kept on the API for checking a run later. Missing ones are skipped.
ARTIFACTS = [
    "result.json", "trips.csv", "tripinfo.xml", "statistics.xml", EDGEDATA, EMISSIONS_EDGEDATA, "tools.log",
    "interventions.json", "interventions.add.xml",
    TRANSIT_STOPS, TRANSIT_TRIPS,  # only with buses
]
MAX_MESSAGE = 4000


class InputMismatch(ValueError):
    pass


@dataclass(frozen=True)
class Outcome:
    status: str  # succeeded / failed (as accepted by the API), or abandoned
    detail: str = ""


def process(client: ApiClient, job: dict, sumo: Sumo, work_dir: Path, log=print) -> Outcome:
    """Run one claimed job to the end and report it. Never raises for a job's own problems."""
    job_dir = work_dir / "jobs" / job["job_id"] / job["attempt_id"]
    heartbeat = Heartbeat(client, job, log)
    heartbeat.start()
    # Cancelled or lease lost: the heartbeat sets `lost`, and SUMO is killed at once.
    sumo = sumo.stopping(heartbeat.lost)
    try:
        inputs = fetch_inputs(client, job, job_dir / "inputs", work_dir / "cache")
        result, out_dir = run(job, inputs, job_dir / "run", sumo)
        if heartbeat.lost.is_set():
            return Outcome("abandoned", heartbeat.reason)
        result["artifacts"] = upload_artifacts(client, job, out_dir)
        return Outcome(client.complete(job, result))
    except ApiConflict as conflict:
        return Outcome("abandoned", conflict.reason)
    except SumoStopped:
        return Outcome("abandoned", heartbeat.reason or "stopped")
    except InputMismatch as error:
        return _fail(client, job, "input_hash_mismatch", str(error))
    except AccessCutError as error:  # rule 4: a candidate that cuts someone off is rejected, with the pairs
        return _fail(client, job, "cuts_access", str(error))
    except InterventionError as error:
        return _fail(client, job, "intervention_error", str(error))
    except TransitError as error:  # a malformed transit.json: the same input fails every time
        return _fail(client, job, "transit_error", str(error))
    except ScenarioError as error:
        return _fail(client, job, "invalid_scenario", str(error))
    except SumoToolError as error:
        return _fail(client, job, f"{error.tool}_exit_{error.returncode}", error.output)
    except ApiError:
        raise  # the API is unreachable: the lease will run out and the job goes back to the queue
    except OSError as error:  # disk full, a file the OS wouldn't open: may work next time
        return _fail(client, job, "worker_io_error", f"{type(error).__name__}: {error}", retryable=True)
    except Exception:  # anything else is a bug in the worker; report it, don't hide it
        return _fail(client, job, "worker_error", traceback.format_exc())
    finally:
        heartbeat.stop()


def fetch_inputs(client: ApiClient, job: dict, target: Path, cache: Path) -> dict[str, Path]:
    """Download the job's inputs (or take them from the cache by hash) and check every hash."""
    files = {}
    target.mkdir(parents=True, exist_ok=True)
    for item in client.inputs(job):
        cached = cache / item["sha256"]
        if not cached.exists() or sha256(cached) != item["sha256"]:
            client.download(item["url"], cached)
        actual = sha256(cached)
        if actual != item["sha256"]:
            cached.unlink()
            raise InputMismatch(f"{item['name']}: expected SHA-256 {item['sha256']}, got {actual}")
        if "/" in item["name"] or "\\" in item["name"] or item["name"].startswith("."):
            raise InputMismatch(f"input name {item['name']!r} is not a plain file name")
        shutil.copyfile(cached, target / item["name"])
        files[item["role"]] = target / item["name"]
    return files


def run(job: dict, inputs: dict[str, Path], out_dir: Path, sumo: Sumo) -> tuple[dict, Path]:
    """Run the scenario with the same pipeline as the command line and build the result."""
    params = job["params"]
    spec, settings = params["scenario"], params.get("settings", {})
    codes = spec.get("interventions") or []
    picked = load_catalog(inputs["catalog"]).pick(codes) if codes else ()
    scenario = Scenario(spec["key"], spec.get("label", spec["key"]), tuple(spec.get("closed_edges", [])), picked)
    simulation = SimulationSettings(end=settings.get("end_s", 3600), seed=settings.get("seed", 42))
    trips = inputs["trips"]
    level = settings.get("demand_level", 1.0)
    if level != 1.0:
        # Find variants runs every scenario at several traffic levels (brief §9).
        # Scaling is deterministic, so every job at one level gets identical trips.
        trips = out_dir.parent / "inputs" / f"trips_{round(level * 100):03d}.xml"
        scale_trips(inputs["trips"], trips, level, settings.get("demand_seed", 42))
    # Buses only when the job asks for them (decision 0005); otherwise exactly as before.
    transit = inputs.get("transit") if settings.get("transit") else None
    if settings.get("transit") and transit is None:
        raise ScenarioError("the job asks for buses but has no transit input")
    used = {role: path for role, path in inputs.items() if role != "transit" or transit is not None}
    source = NetworkSource(net=inputs["net"], trips=trips, transit=transit)
    outcome = run_scenario(sumo, source, scenario, simulation, out_dir)

    entry = scenario_entry(outcome)
    if outcome.patch is not None:
        net = sumolib.net.readNet(str(out_dir / "scenario.net.xml"))
        entry["interventions"] = outcome.patch.contract_items(net) if net.hasGeoProj() else [
            {"id": i.id, "variant": i.variant, "label": i.label, "changes_routes": i.changes_routes}
            for i in picked
        ]
    result = {
        "schema_version": RESULT_SCHEMA_VERSION,
        "job_id": job["job_id"],
        "attempt_id": job["attempt_id"],
        "region": params.get("region"),
        "scenario": entry,
        "edges": read_edgedata(out_dir / EDGEDATA, out_dir / EMISSIONS_EDGEDATA),
        "intervention_table": outcome.patch.table if outcome.patch else [],
        "input_hashes": {item.name: sha256(item) for item in [*used.values(), trips]},  # only what the run read
        "demand_level": level,
        "engine_version": sumo.version(),
        "application_revision": _git_revision(),
        "seeds": {"routing": simulation.seed, "simulation": simulation.seed},
        "simulation_window": {"begin_s": 0, "end_s": simulation.end},
        "wall_time_s": outcome.wall_time_s,
    }
    return result, out_dir


def upload_artifacts(client: ApiClient, job: dict, out_dir: Path) -> list[dict]:
    uploaded = []
    for name in ARTIFACTS:
        path = out_dir / name
        if path.exists():
            digest = sha256(path)
            client.upload(job, name, path, digest)
            uploaded.append({"name": name, "sha256": digest, "size": path.stat().st_size})
    write_json(out_dir / "artifacts.json", {"artifacts": uploaded})
    return uploaded


class Heartbeat(threading.Thread):
    """Keeps the lease alive while the job runs (brief §12.3: every 10 s, lease 45 s)."""

    def __init__(self, client: ApiClient, job: dict, log):
        super().__init__(daemon=True, name=f"heartbeat-{job['job_id']}")
        self.client, self.job, self.log = client, job, log
        self.interval_s = job.get("heartbeat_s", 10)
        self.lost = threading.Event()
        self.reason = ""
        self._stop = threading.Event()

    def run(self):
        while not self._stop.wait(self.interval_s):
            try:
                if self.client.heartbeat(self.job)["cancel"]:
                    self._lose("job_cancelled")
                    return
            except ApiConflict as conflict:
                self._lose(conflict.reason)
                return
            except ApiError as error:  # a network blip: try again at the next beat
                self.log(f"heartbeat failed, retrying: {error}")

    def _lose(self, reason: str):
        self.reason = reason
        self.lost.set()
        self.log(f"job {self.job['job_id']}: stopping, {reason}")

    def stop(self):
        self._stop.set()


def _fail(client: ApiClient, job: dict, code: str, message: str, retryable: bool = False) -> Outcome:
    try:
        return Outcome(client.fail(job, code[:64], message[-MAX_MESSAGE:], retryable), code)
    except ApiConflict as conflict:
        return Outcome("abandoned", conflict.reason)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()
