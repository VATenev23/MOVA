"""Put the jobs of a finished experiment together into one comparison document.

The shape is packages/contracts/comparison.schema.json (v1), the same file
the web app reads as a fixture, so the map doesn't change when the numbers
start coming from the database.

Every number comes from a worker's result. This file only puts them side by
side and subtracts, with the same rules as simulation.accounting.compare_groups
and simulation.contract (the API doesn't install the simulation package, so
those few lines are repeated here; the tests check they agree).

Before returning, the contract's own rules are checked (counts add up, the
same demand in every scenario, the same inputs and engine). A document that
breaks them is never shown as a result.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from simulation.contract import transit_problems
from simulation.transit import compare as compare_transit

from . import storage

SCHEMA_VERSION = 1


class ComparisonProblem(Exception):
    """The results can't honestly be shown side by side. `problems` says why."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def comparisons_to_make(keys: list[str]) -> list[tuple[str, str]]:
    """A -> B, A -> C, and B -> C: a variant is judged against the closure (brief §4)."""
    pairs = [("A", k) for k in keys if k != "A"]
    if "B" in keys and "C" in keys:
        pairs.append(("B", "C"))
    return pairs


def build(*, experiment_id: str, finished_at: datetime | None, region: Any, results: dict[str, dict]) -> dict:
    """`results`: each job's accepted result by scenario key ("A", "B", "C")."""
    problems = _same_run_conditions(results)
    scenarios = [results[k]["scenario"] for k in sorted(results)]
    problems += rule_problems(scenarios)
    if problems:
        raise ComparisonProblem(problems)

    first = results[min(results)]
    groups = {s["key"]: s["groups"] for s in scenarios}
    document = {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": experiment_id,
        "region": {"id": region.slug, "name": region.name},
        "data_level": region.data_level,
        "source": {
            "run_id": experiment_id,
            "engine_version": first["engine_version"],
            "application_revision": first.get("application_revision"),
            "created_at": (finished_at or datetime.now()).isoformat(),
            "input_hashes": first["input_hashes"],
            "seeds": first["seeds"],
        },
        "simulation_window": first["simulation_window"],
        "scenarios": scenarios,
        "comparisons": [
            {"base": base, "variant": variant,
             "groups": compare_groups(groups[base], groups[variant], base, variant)}
            for base, variant in comparisons_to_make(sorted(results))
        ],
        "streets": streets(region.config["streets_sha256"], results),
    }
    # Buses (decision 0005): per-line changes when both sides ran with buses, and the
    # same bus rules the simulation checks (one implementation, simulation/contract.py).
    by_key = {s["key"]: s for s in scenarios}
    for comparison in document["comparisons"]:
        old, new = by_key[comparison["base"]].get("transit"), by_key[comparison["variant"]].get("transit")
        if old is not None and new is not None:
            comparison["transit"] = compare_transit(old, new)
    problems = transit_problems(document)
    if problems:
        raise ComparisonProblem(problems)
    return document


def compare_groups(base: dict, variant: dict, base_key: str, variant_key: str) -> dict:
    """Variant minus base, per group (simulation.accounting.compare_groups + contract._group_change)."""
    out = {}
    for group in sorted(set(base) | set(variant)):
        b, v = base.get(group), variant.get(group)
        if b is None or v is None:
            out[group] = {"only_in": base_key if v is None else variant_key}
            continue
        out[group] = {
            "completion_rate_change": v["completion_rate"] - b["completion_rate"],
            "mean_time_change_s": _diff(v["mean_time_s"], b["mean_time_s"]),
            "mean_time_change_pct": _pct(v["mean_time_s"], b["mean_time_s"]),
            "p90_time_change_s": _diff(v["p90_time_s"], b["p90_time_s"]),
            "same_trips_completed": b["arrived"] == v["arrived"] == b["expected"],
        }
    return out


def streets(streets_sha256: str, results: dict[str, dict]) -> dict:
    """The region's street lines with each scenario's numbers. No numbers for an edge means nobody drove there."""
    geometry = json.loads(storage.input_path(streets_sha256).read_text(encoding="utf-8"))
    for feature in geometry["features"]:
        props = feature["properties"]
        edge = props["edge_id"]
        props["closed_in"] = [k for k in sorted(results) if edge in results[k]["scenario"]["closed_edges"]]
        props["scenarios"] = {k: results[k]["edges"].get(edge, {"vehicles": 0, "mean_travel_time_s": None})
                              for k in sorted(results)}
    return geometry


def rule_problems(scenarios: list[dict]) -> list[str]:
    """The rules the schema can't express (simulation.contract.rule_problems)."""
    problems, expected = [], set()
    for scenario in scenarios:
        key = scenario["key"]
        for group, m in scenario["groups"].items():
            counted = m["arrived"] + m["running"] + m["not_departed"] + m["unroutable"] + m["missing"]
            if counted != m["expected"]:
                problems.append(f"{key}/{group}: {counted} trips counted, {m['expected']} expected")
        profile = scenario.get("time_profile")
        if profile:  # optional (packages/contracts): its 10-minute steps must add up like the groups
            everyone = scenario["groups"]["all"]
            if sum(b["departing"] for b in profile) != everyone["expected"]:
                problems.append(f"{key}: time_profile departing doesn't add up to the expected trips")
            if sum(b["arrived"] for b in profile) != everyone["arrived"]:
                problems.append(f"{key}: time_profile arrived doesn't add up to the arrived trips")
        quality = scenario["quality"]
        if quality["passed"] != (not quality["reasons"]):
            problems.append(f"{key}: quality.passed doesn't match its reasons")
        expected.add(scenario["groups"]["all"]["expected"])
    if len(expected) > 1:
        problems.append(f"scenarios have different trip demand: {sorted(expected)} expected trips")
    return problems


def _same_run_conditions(results: dict[str, dict]) -> list[str]:
    """A/B/C must come from the same trips, network, engine and seeds, or the comparison means nothing."""
    problems = []
    for field in ("input_hashes", "engine_version", "seeds", "simulation_window"):
        values = {json.dumps(r.get(field), sort_keys=True) for r in results.values()}
        if len(values) > 1:
            problems.append(f"the scenarios differ in {field}")
    return problems


def _diff(new: float | None, old: float | None) -> float | None:
    return None if new is None or old is None else new - old


def _pct(new: float | None, old: float | None) -> float | None:
    # A zero or missing base makes a percentage meaningless (brief §8.2).
    if new is None or old is None or old == 0:
        return None
    return (new - old) / old * 100
