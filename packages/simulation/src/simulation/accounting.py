"""Trip accounting and metrics (brief §8).

Every expected trip ends in exactly one status, and the counts must add up to
the number of expected trips. Nothing is dropped silently.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Iterable

from .outputs import ExpectedTrip, TripRecord

ARRIVED = "arrived"
RUNNING = "running"  # still in the network when the simulation ended
NOT_DEPARTED = "not_departed"  # routed but never inserted
UNROUTABLE = "unroutable"  # no route exists on this network
MISSING = "missing"  # routed, but SUMO wrote no record: a pipeline error

STATUSES = (ARRIVED, RUNNING, NOT_DEPARTED, UNROUTABLE, MISSING)
ALL_GROUPS = "all"


@dataclass(frozen=True)
class TripOutcome:
    id: str
    group: str
    status: str
    travel_time: float | None  # arrived only: duration + departDelay
    time_lower_bound: float | None  # running / not departed: end - desired depart


@dataclass(frozen=True)
class GroupMetrics:
    expected: int
    arrived: int
    running: int
    not_departed: int
    unroutable: int
    missing: int
    completion_rate: float
    mean_time: float | None  # over arrived trips; None when nobody arrived
    p90_time: float | None
    total_time: float  # arrived times + lower bounds of unfinished trips
    total_time_is_lower_bound: bool  # True when not every trip arrived

    def to_dict(self) -> dict:
        return asdict(self)


def classify(
    expected: list[ExpectedTrip],
    routed_ids: set[str],
    records: list[TripRecord],
    end_time: float,
) -> tuple[list[TripOutcome], list[str]]:
    """Give every expected trip one status.

    Returns the outcomes and the ids of records that match no expected trip
    (which should never happen and fails the quality check).
    """
    by_id = {r.id: r for r in records}
    outcomes = []
    for trip in expected:
        record = by_id.get(trip.id)
        if trip.id not in routed_ids:
            outcomes.append(TripOutcome(trip.id, trip.group, UNROUTABLE, None, None))
        elif record is None:
            outcomes.append(TripOutcome(trip.id, trip.group, MISSING, None, None))
        elif record.arrival >= 0:
            # T = duration + departDelay (brief §8.1); timeLoss is something else.
            travel = record.duration + record.depart_delay
            outcomes.append(TripOutcome(trip.id, trip.group, ARRIVED, travel, None))
        else:
            status = RUNNING if record.depart >= 0 else NOT_DEPARTED
            bound = end_time - trip.desired_depart
            outcomes.append(TripOutcome(trip.id, trip.group, status, None, bound))
    expected_ids = {t.id for t in expected}
    unexpected = sorted(r.id for r in records if r.id not in expected_ids)
    return outcomes, unexpected


def summarize(outcomes: Iterable[TripOutcome]) -> dict[str, GroupMetrics]:
    """Metrics per origin->destination group plus an "all" group."""
    groups: dict[str, list[TripOutcome]] = defaultdict(list)
    for o in outcomes:
        groups[o.group].append(o)
        groups[ALL_GROUPS].append(o)
    return {name: _group_metrics(items) for name, items in sorted(groups.items())}


def _group_metrics(items: list[TripOutcome]) -> GroupMetrics:
    counts = {s: 0 for s in STATUSES}
    for o in items:
        counts[o.status] += 1
    if sum(counts.values()) != len(items):
        raise AssertionError("trip statuses don't add up to expected trips")

    times = sorted(o.travel_time for o in items if o.travel_time is not None)
    bounds = [o.time_lower_bound for o in items if o.time_lower_bound is not None]
    return GroupMetrics(
        expected=len(items),
        arrived=counts[ARRIVED],
        running=counts[RUNNING],
        not_departed=counts[NOT_DEPARTED],
        unroutable=counts[UNROUTABLE],
        missing=counts[MISSING],
        completion_rate=counts[ARRIVED] / len(items) if items else 0.0,
        mean_time=sum(times) / len(times) if times else None,
        p90_time=percentile_nearest_rank(times, 90),
        total_time=sum(times) + sum(bounds),
        total_time_is_lower_bound=counts[ARRIVED] < len(items),
    )


def percentile_nearest_rank(sorted_values: list[float], pct: float) -> float | None:
    """Smallest value such that at least pct% of values are <= it. None if empty."""
    if not sorted_values:
        return None
    rank = math.ceil(pct / 100 * len(sorted_values))
    return sorted_values[max(rank, 1) - 1]


QUALITY_MESSAGES = {
    "unroutable": "{} trips have no route",
    "missing_record": "{} routed trips have no SUMO record",
    "unfinished": "{} trips did not finish inside the simulation window",
    "teleports": "{} teleports",
    "unexpected_record": "{} records match no expected trip",
}


def quality_codes(
    metrics: GroupMetrics, teleports: int, unexpected_ids: list[str]
) -> list[dict]:
    """Why a run must not be recommended, as codes the UI can translate (brief §8.2).

    Empty list means it passed. The codes are the ones in
    packages/contracts/comparison.schema.json.
    """
    counts = {
        "unroutable": metrics.unroutable,
        "missing_record": metrics.missing,
        "unfinished": metrics.running + metrics.not_departed,
        "teleports": teleports,
        "unexpected_record": len(unexpected_ids),
    }
    return [{"code": code, "count": n} for code, n in counts.items() if n]


def quality_reasons(
    metrics: GroupMetrics, teleports: int, unexpected_ids: list[str]
) -> list[str]:
    """The same reasons as English sentences, for logs and the terminal report."""
    return [
        QUALITY_MESSAGES[r["code"]].format(r["count"])
        for r in quality_codes(metrics, teleports, unexpected_ids)
    ]


def compare_groups(
    base: dict[str, GroupMetrics], variant: dict[str, GroupMetrics]
) -> dict[str, dict]:
    """Variant minus base, per group. Percent change only where it's defined."""
    result = {}
    for group in sorted(set(base) | set(variant)):
        b, v = base.get(group), variant.get(group)
        if b is None or v is None:
            result[group] = {
                "note": "group exists in only one scenario",
                "only_in": "variant" if b is None else "base",
            }
            continue
        result[group] = {
            "completion_rate_change": v.completion_rate - b.completion_rate,
            "mean_time_change": _diff(v.mean_time, b.mean_time),
            "mean_time_change_pct": _pct(v.mean_time, b.mean_time),
            "p90_time_change": _diff(v.p90_time, b.p90_time),
            "same_trips_completed": b.arrived == v.arrived == b.expected,
        }
    return result


def _diff(new: float | None, old: float | None) -> float | None:
    return None if new is None or old is None else new - old


def _pct(new: float | None, old: float | None) -> float | None:
    # A zero or missing base makes a percentage meaningless (brief §8.2).
    if new is None or old is None or old == 0:
        return None
    return (new - old) / old * 100


TIME_STEP_S = 600  # 10 minutes


def time_profile(expected, outcomes, step_s: float = TIME_STEP_S) -> list[dict]:
    """The trips by when they wanted to leave, in steps of `step_s` (packages/contracts, "time_profile").

    For each step: how many wanted to leave then, how many of those arrived,
    and their mean travel time (None when none arrived: null is not 0).
    Every expected trip is in exactly one step, so the steps add up to the
    scenario's expected and arrived counts.
    """
    by_id = {o.id: o for o in outcomes}
    last = max((t.desired_depart for t in expected), default=0.0)
    steps = int(last // step_s) + 1
    bins = [{"begin_s": i * step_s, "end_s": (i + 1) * step_s, "departing": 0, "times": []} for i in range(steps)]
    for trip in expected:
        b = bins[int(trip.desired_depart // step_s)]
        b["departing"] += 1
        outcome = by_id.get(trip.id)
        if outcome is not None and outcome.status == ARRIVED:
            b["times"].append(outcome.travel_time)
    return [
        {"begin_s": b["begin_s"], "end_s": b["end_s"], "departing": b["departing"], "arrived": len(b["times"]),
         "mean_time_s": sum(b["times"]) / len(b["times"]) if b["times"] else None}
        for b in bins
    ]
