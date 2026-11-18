"""„Намери варианти“ on the workers (brief §9, decision 0003).

The rules are not repeated here: candidates, judging and confirming come from
packages/simulation (simulation.variants), the same code as the command-line
search `python -m simulation.find_variants`. This file only turns them into
jobs and back:

    stage 1   A, B and every candidate at each traffic level, seed 42
    judge     when every stage-1 job has finished (succeeded or failed)
    stage 2   B and the finalists again with seeds 43 and 44 at every level
    confirm   when stage 2 has finished: the experiment succeeds

A failed run is data, not a failed search: a candidate that cuts off a zone
or teleports is reported as never recommended, with the reason. The search
itself fails only if it can't be judged at all, and it is cancelled if a job
was cancelled.

The result has the shape of packages/contracts/variants.schema.json and is
built from the jobs every time it is asked for, so nothing is stored twice.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from simulation.find_variants import variant_problems
from simulation.interventions import load_catalog
from simulation.variants import (
    BASE,
    DEFAULT_LEVELS,
    OBJECTIVE_LABELS,
    Candidate,
    RunSummary,
    candidates,
    confirm,
    finalists,
    judge,
)
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import storage

KIND = "find_variants"
STAGE1_SEED = 42
STAGE2_SEEDS = (43, 44)
DEMAND_SEED = 42  # the trip subset kept or copied at 0.8 / 1.2 (simulation.variants.scale_trips)
MAP_LEVEL = 1.0  # a finalist's map: stage 1 at the assumed traffic itself

OBJECTIVES = {
    "mean_change_s": "средна промяна на времето за пътуване спрямо B, осреднена за сравнените пускания (по-малко е по-добре)",
    "worst_group_change_s": "най-голямото увеличение на средното време за една група пътувания спрямо B",
    "changes": "брой промени",
}
LIMITS = [
    "Маршрутите се избират преди всяко пускане, при свободно движение. Намеси, които само променят "
    "закъсненията (светофар, предимство), може да са подценени: в действителност част от шофьорите "
    "биха ги заобиколили.",
    "Трафикът е допуснат (домове → център), не е измерен. Нивата 0,8 и 1,2 само мащабират това допускане.",
]


class SearchProblem(Exception):
    """The search result breaks the contract's rules. `problems` says how."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


# --- planning ---

def plan(config: dict[str, Any]) -> dict[str, Any]:
    """What one search will run, frozen into the experiment when it starts."""
    catalog = load_catalog(storage.input_path(_catalog_sha(config)))
    planned, rejected = candidates(catalog, config["catalog"].get("pairs", []))
    return {
        "levels": list(DEFAULT_LEVELS),
        "seeds": {"stage1": [STAGE1_SEED], "stage2": list(STAGE2_SEEDS), "demand": DEMAND_SEED},
        "candidates": [
            {"name": c.name, "interventions": [
                {"code": code, "id": catalog.items[code].id, "variant": catalog.items[code].variant,
                 "label": catalog.items[code].label, "changes_routes": catalog.items[code].changes_routes}
                for code in c.codes]}
            for c in planned
        ],
        "rejected_before_running": [{"name": r.name, "reason": r.reason} for r in rejected],
    }


def stage1_jobs(config: dict[str, Any], search: dict[str, Any]) -> list[dict[str, Any]]:
    names = ["A", BASE, *(c["name"] for c in search["candidates"])]
    return [job_params(config, search, name, level, STAGE1_SEED, 1) for level in search["levels"] for name in names]


def stage2_jobs(config: dict[str, Any], search: dict[str, Any], names: list[str]) -> list[dict[str, Any]]:
    return [job_params(config, search, name, level, seed, 2)
            for level in search["levels"] for seed in search["seeds"]["stage2"] for name in [BASE, *names]]


def job_params(config: dict, search: dict, name: str, level: float, seed: int, stage: int) -> dict:
    """The worker's params (apps/worker job.py) for one run of one candidate."""
    closure = config["closure"]
    if name == "A":
        scenario = {"key": "A", "label": "без промяна"}
    elif name == BASE:
        scenario = {"key": "B", "label": f"{closure['street']} затворена",
                    "closed_edges": closure["closed_edges"]}
    else:
        codes = next(c for c in search["candidates"] if c["name"] == name)["interventions"]
        scenario = {"key": "C", "label": f"{closure['street']} затворена + {name}",
                    "closed_edges": closure["closed_edges"], "interventions": [i["code"] for i in codes]}
    return {
        "region": config["region"],
        "scenario": scenario,
        "settings": {**config["simulation"], "seed": seed, "demand_level": level,
                     "demand_seed": search["seeds"]["demand"]},
        "inputs": config["inputs"],
        "search": {"candidate": name, "level": level, "seed": seed, "stage": stage},
    }


def insert_jobs(session: Session, experiment_id: UUID, jobs: list[dict]) -> None:
    for i, params in enumerate(jobs):
        # A microsecond apart: workers take the oldest first, so the plan's order holds.
        session.execute(text("""
            INSERT INTO jobs (experiment_id, scenario_key, params, created_at)
            VALUES (:e, :k, CAST(:p AS jsonb), clock_timestamp() + make_interval(secs => :i * 0.000001))
        """), {"e": experiment_id, "k": params["scenario"]["key"],
               "p": json.dumps(params, ensure_ascii=False), "i": i})


# --- moving on between stages (called with the experiment row locked) ---

def advance(session: Session, experiment_id: UUID) -> bool:
    """For a search: judge stage 1 and queue stage 2, or finish. False for any other experiment.

    queue._update_experiment calls this after locking the experiment row, so
    two workers finishing the last two stage-1 jobs can't both queue stage 2.
    """
    row = session.execute(text("SELECT kind, status, plan FROM experiments WHERE id = :e"),
                          {"e": experiment_id}).one()
    if row.kind != KIND:
        return False
    if row.status in ("succeeded", "failed", "cancelled"):
        return True
    jobs = _jobs(session, experiment_id)
    if any(j.status in ("queued", "running") for j in jobs):
        return True
    if any(j.status == "cancelled" for j in jobs):
        _finish(session, experiment_id, "cancelled")
        return True

    search = row.plan["search"]
    if not any(j.params["search"]["stage"] == 2 for j in jobs):
        verdicts = judge(_planned(search), _runs(jobs, stage=1), tuple(search["levels"]),
                         tuple(search["seeds"]["stage1"]))
        chosen = [v.name for v in finalists(verdicts)]
        if chosen:
            insert_jobs(session, experiment_id, stage2_jobs(row.plan, search, chosen))
            return True
    _finish(session, experiment_id, "succeeded")
    return True


def _finish(session: Session, experiment_id: UUID, status: str) -> None:
    session.execute(text("""
        UPDATE experiments SET status = :s, finished_at = now()
        WHERE id = :e AND status NOT IN ('succeeded', 'failed', 'cancelled')
    """), {"s": status, "e": experiment_id})


def _jobs(session: Session, experiment_id: UUID):
    return session.execute(text("""
        SELECT status, params, result, error_code FROM jobs WHERE experiment_id = :e ORDER BY created_at
    """), {"e": experiment_id}).all()


def _planned(search: dict) -> list[Candidate]:
    return [Candidate(tuple(i["code"] for i in c["interventions"])) for c in search["candidates"]]


def _runs(jobs, stage: int | None = None) -> list[RunSummary]:
    runs = []
    for job in jobs:
        s = job.params["search"]
        if stage is not None and s["stage"] != stage:
            continue
        if job.status == "succeeded":
            runs.append(RunSummary.from_contract(s["candidate"], s["level"], s["seed"], job.result["scenario"]))
        elif job.status == "failed":
            runs.append(RunSummary.failed(s["candidate"], s["level"], s["seed"], _reason(job.error_code)))
    return runs


def _reason(error_code: str | None) -> str:
    """A failed run's reason code for the contract: the access check, a bad scenario, or anything else."""
    if error_code == "cuts_access":
        return "cuts_access"
    if error_code in ("invalid_scenario", "invalid_intervention", "intervention_error"):
        return "invalid_scenario"
    return "run_failed"


# --- the result document ---

def document(session: Session, experiment_id: UUID, region: Any) -> dict[str, Any]:
    """The finished search in the shape of packages/contracts/variants.schema.json."""
    row = session.execute(text("SELECT plan, created_at, finished_at FROM experiments WHERE id = :e"),
                          {"e": experiment_id}).one()
    search = row.plan["search"]
    jobs = _jobs(session, experiment_id)
    levels, stage1_seeds = tuple(search["levels"]), tuple(search["seeds"]["stage1"])
    planned = _planned(search)
    stage1_runs, reruns = _runs(jobs, stage=1), _runs(jobs, stage=2)

    stage1 = judge(planned, stage1_runs, levels, stage1_seeds)
    chosen = finalists(stage1)
    failures = confirm(chosen, reruns)
    all_seeds = (*stage1_seeds, *search["seeds"]["stage2"])
    chosen_names = {v.name for v in chosen}
    final = judge([c for c in planned if c.name in chosen_names], stage1_runs + reruns, levels, all_seeds) \
        if chosen else []

    results = [j.result for j in jobs if j.status == "succeeded"]
    first = results[0] if results else {}
    finished = row.finished_at or datetime.now(timezone.utc)
    summary = {
        "schema_version": 1,
        "experiment_id": str(experiment_id),
        "run_id": str(experiment_id),
        "created_at": row.created_at.isoformat(),
        "region": {"id": region.slug, "name": region.name},
        "data_level": region.data_level,
        "application_revision": first.get("application_revision"),
        "engine_version": first.get("engine_version") or "unknown",
        "closure": {"street": row.plan["closure"]["street"], "sumo_edges": row.plan["closure"]["closed_edges"]},
        "traffic_levels": [{"level": level, "trips": _trips_at(jobs, level)} for level in levels],
        "seeds": search["seeds"],
        "candidates": search["candidates"],
        "rejected_before_running": search["rejected_before_running"],
        "runs": [{"candidate": r.candidate, "level": r.level, "seed": r.seed, "passed": r.passed,
                  "reasons": list(r.reasons), "mean_time_s": r.mean_time_s} for r in stage1_runs + reruns],
        "stage1": [_verdict(v) for v in stage1],
        "finalists": [
            {**_verdict(v),
             "labels": [OBJECTIVE_LABELS[k] for k in next(s for s in stage1 if s.name == v.name).finalist_for],
             "confirmed": v.name not in failures,
             "rerun_failures": failures.get(v.name, [])}
            for v in final
        ],
        "objectives": OBJECTIVES,
        "limits": LIMITS,
        "wall_time_s": round((finished - row.created_at).total_seconds(), 1),
    }
    problems = _level_problems(jobs) + variant_problems(summary)
    if problems:
        raise SearchProblem(problems)
    return summary


def _level_problems(jobs) -> list[str]:
    """Every result must say it ran at the traffic level its job asked for.

    A worker older than traffic levels ignores settings.demand_level and runs
    the full trip file: its numbers would look valid but compare the wrong
    traffic. Such a search is refused, never shown.
    """
    problems = []
    for job in jobs:
        if job.status != "succeeded":
            continue
        asked = job.params["search"]["level"]
        ran = job.result.get("demand_level")
        if ran is None or abs(ran - asked) > 1e-9:
            problems.append(f"{job.params['search']['candidate']} at traffic {asked:g}: the worker reported "
                            f"{'no traffic level' if ran is None else f'traffic {ran:g}'} (update the worker)")
    return problems


def finalist_results(session: Session, experiment_id: UUID, name: str) -> dict[str, dict]:
    """A, B and one finalist at the assumed traffic, stage 1: what its map compares."""
    wanted = {"A": "A", BASE: "B", name: "C"}
    results = {}
    for job in _jobs(session, experiment_id):
        s = job.params["search"]
        if s["stage"] == 1 and s["level"] == MAP_LEVEL and s["candidate"] in wanted and job.status == "succeeded":
            results[wanted[s["candidate"]]] = job.result
    return results


def _trips_at(jobs, level: float) -> int:
    """How many trips the scaled file had: what the workers counted (expected trips) at that level."""
    for job in jobs:
        if job.status == "succeeded" and job.params["search"]["level"] == level:
            return job.result["scenario"]["groups"]["all"]["expected"]
    base = next((j.result["scenario"]["groups"]["all"]["expected"] for j in jobs
                 if j.status == "succeeded" and j.params["search"]["level"] == 1.0), None)
    return round(base * level) if base is not None else 0


def _verdict(v) -> dict:
    return {
        "name": v.name, "changes": v.changes, "valid": v.valid, "why_invalid": v.why_invalid,
        "out_of_range": v.out_of_range, "compared_runs": v.compared_runs, "faster_in_runs": v.faster_in_runs,
        "mean_change_s": v.mean_change_s, "worst_group_change_s": v.worst_group_change_s,
        "worst_group": v.worst_group, "dominated_by": v.dominated_by,
    }


def _catalog_sha(config: dict) -> str:
    return next(i["sha256"] for i in config["inputs"] if i["role"] == "catalog")
