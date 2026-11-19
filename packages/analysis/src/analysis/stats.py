"""Small pure functions for the measurements, kept apart so they can be tested without a database."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from statistics import mean, median


def speedup(t_one: list[float], t_many: list[float]) -> dict:
    """T_one / T_many from repeated wall times: median ratio plus the range over all pairings.

    The range uses the slowest and fastest runs of each side, so it is the
    widest honest spread, not a confidence interval.
    """
    if not t_one or not t_many:
        raise ValueError("need at least one run on each side")
    return {
        "median": median(t_one) / median(t_many),
        "min": min(t_one) / max(t_many),
        "max": max(t_one) / min(t_many),
    }


def summary(values: list[float]) -> dict:
    return {"n": len(values), "min": min(values), "median": median(values), "mean": mean(values), "max": max(values)}


def acceptance_problems(attempts: list[dict], jobs: list[dict]) -> list[str]:
    """Why a finished experiment broke "one accepted completion per job" (brief §12.3). Empty means fine.

    `attempts`: rows of job_attempts (job_id, id, outcome).
    `jobs`: rows of jobs (id, status, attempt_id, result_attempt_id).
    """
    problems = []
    succeeded = Counter(a["job_id"] for a in attempts if a["outcome"] == "succeeded")
    for job in jobs:
        n = succeeded.get(job["id"], 0)
        if job["status"] == "succeeded" and n != 1:
            problems.append(f"job {job['id']}: {n} succeeded attempts")
        if job["status"] == "succeeded" and job["result_attempt_id"] != job["attempt_id"]:
            problems.append(f"job {job['id']}: the stored result is from attempt {job['result_attempt_id']}, "
                            f"not the accepted attempt {job['attempt_id']}")
    still_running = [a for a in attempts if a["outcome"] == "running"]
    if still_running:
        problems.append(f"{len(still_running)} attempts still marked running")
    return problems


def seconds(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds()


def naive_choices(document: dict, seed: int = 42) -> list[dict]:
    """What two simpler methods would pick at each traffic level, from the search's own stage-1 runs.

    - fastest_any: the lowest mean trip time, ignoring the quality check;
    - fastest_valid: the lowest mean among runs that pass the quality check.
    Each is set against B at that level. Our method instead needs a candidate
    to be valid wherever B is, and compares across levels (decision 0003).
    `document` is the variants.schema.json result.
    """
    out = []
    for level in sorted({r["level"] for r in document["runs"]}):
        runs = [r for r in document["runs"] if r["level"] == level and r["seed"] == seed]
        b = next(r for r in runs if r["candidate"] == "B")
        candidates = [r for r in runs if r["candidate"] not in ("A", "B") and r["mean_time_s"] is not None]
        valid = [r for r in candidates if r["passed"]]

        def pick(pool):
            if not pool:
                return None
            r = min(pool, key=lambda r: r["mean_time_s"])
            return {"candidate": r["candidate"], "mean_time_s": r["mean_time_s"], "passed": r["passed"],
                    "reasons": r["reasons"], "change_vs_B_s": r["mean_time_s"] - b["mean_time_s"]}

        out.append({
            "level": level,
            "B": {"mean_time_s": b["mean_time_s"], "passed": b["passed"], "reasons": b["reasons"]},
            "fastest_any": pick(candidates),
            "fastest_valid": pick(valid),
        })
    return out
