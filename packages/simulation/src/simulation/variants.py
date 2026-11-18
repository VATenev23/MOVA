"""Find variants (brief §9): which catalog interventions make the closure easier to live with.

The search is small and explainable on purpose:

1. Candidates are every single catalog item plus the agreed pairs
   (interventions.json `pairs`). Excluded pairs are listed with their reason,
   never silently skipped. The closure is in every candidate.
2. Every candidate and B run at several traffic levels (default 0.8 / 1.0 /
   1.2 of the assumed demand) with the same seed. A and B are the references.
3. A candidate is *valid* only if its run exists and passed the quality
   check (§8.2) at every level and seed where B passed. A missing run, an
   unfinished trip, a teleport or a cut-off zone makes it invalid, and an
   invalid candidate is never recommended, however fast it looks. Where B
   itself fails, the model is outside its working range: that run judges no
   candidate and is reported as out of range.
4. Valid candidates are scored against B at the same level and seed:
   - mean_change_s: the mean trip time change, averaged over the runs;
   - worst_group_change_s: the largest mean time increase of any
     origin -> destination group in any run (who loses most);
   - changes: how many interventions it needs.
   All three are minimised. B itself (0 changes, 0 s) takes part, so a
   candidate that is no better than doing nothing is dominated by B.
5. The non-dominated candidates are the finalists, at most three: the best
   of each objective. They are rerun with more seeds; a finalist that fails
   any rerun is dropped with the reason. Until that check the result is
   preliminary.

Traffic levels scale the trip file (`scale_trips`): fewer trips by keeping a
fixed subset, more by copying a fixed subset with new departure times. A, B
and every candidate at one level get the identical trip file.
"""

from __future__ import annotations

import hashlib
import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .accounting import ALL_GROUPS
from .interventions import Catalog, InterventionError

DEFAULT_LEVELS = (0.8, 1.0, 1.2)
MAX_CANDIDATES = 12  # brief §9: up to 12 candidates in the first version
MAX_FINALISTS = 3
BASE = "B"

# Labels for the finalists, in Bulgarian for the UI (brief §9 gives these examples).
OBJECTIVE_LABELS = {
    "mean_change_s": "най-кратки пътувания сред проверените",
    "worst_group_change_s": "най-малко влошаване за отделни групи",
    "changes": "най-малко промени",
}


# --- 1. candidates ---

@dataclass(frozen=True)
class Candidate:
    codes: tuple[str, ...]  # catalog codes, e.g. ("C1a", "C3")

    @property
    def name(self) -> str:
        return "+".join(self.codes)


@dataclass(frozen=True)
class Rejected:
    name: str
    reason: str


def candidates(catalog: Catalog, pairs: list[list[str]], limit: int = MAX_CANDIDATES):
    """Singles and agreed pairs, in catalog order. Returns (candidates, rejected).

    A pair the catalog refuses (an excluded combination, two variants of one
    item) is rejected with the catalog's reason. Over `limit`, the extra
    candidates are rejected too, so the cut is visible, not hidden.
    """
    planned: list[Candidate] = []
    rejected: list[Rejected] = []
    for codes in [[code] for code in catalog.items] + [list(p) for p in pairs]:
        name = "+".join(codes)
        try:
            catalog.pick(codes)
        except InterventionError as error:
            rejected.append(Rejected(name, str(error)))
            continue
        if any(c.codes == tuple(codes) for c in planned):
            continue
        planned.append(Candidate(tuple(codes)))
    for extra in planned[limit:]:
        rejected.append(Rejected(extra.name, f"over the limit of {limit} candidates per search (brief §9)"))
    return planned[:limit], rejected


# --- 2. traffic levels ---

def scale_trips(source: Path, target: Path, level: float, seed: int = 42) -> int:
    """Write the trips of `source` scaled to `level` (e.g. 0.8 or 1.2) into `target`.

    Below 1 the trips with the smallest stable hash are kept; above 1 those
    are copied (id suffix "x") with a new random departure inside the same
    window. The count is exactly round(n * level). Same inputs, same file.
    Returns the number of trips written.
    """
    if not 0 < level <= 2:
        raise ValueError(f"traffic level {level} must be in (0, 2]")
    root = ET.parse(source).getroot()
    trips = list(root.iter("trip"))
    ranked = sorted(trips, key=lambda t: _stable_rank(seed, t.attrib["id"]))
    target_count = round(len(trips) * level)
    if level <= 1:
        kept = set(id(t) for t in ranked[:target_count])
        result = [t for t in trips if id(t) in kept]
    else:
        departs = [float(t.attrib["depart"]) for t in trips]
        begin, end = min(departs), max(departs)
        rng = random.Random(f"{seed}:copies")
        copies = []
        for original in ranked[: target_count - len(trips)]:
            copy = ET.fromstring(ET.tostring(original))
            copy.attrib["id"] = original.attrib["id"] + "x"
            copy.attrib["depart"] = f"{rng.uniform(begin, end):.1f}"
            copies.append(copy)
        result = trips + copies
    result.sort(key=lambda t: float(t.attrib["depart"]))  # SUMO reads trips in departure order
    out = ET.Element("routes")
    out.extend(result)
    ET.indent(out)
    ET.ElementTree(out).write(target, encoding="utf-8", xml_declaration=True)
    return len(result)


def _stable_rank(seed: int, trip_id: str) -> str:
    return hashlib.sha256(f"{seed}:{trip_id}".encode()).hexdigest()


# --- 3-5. judging the runs ---

@dataclass(frozen=True)
class RunSummary:
    """What the choice needs from one simulation run."""

    candidate: str  # "A", "B" or a candidate name such as "C1a+C3"
    level: float
    seed: int
    passed: bool
    reasons: tuple[str, ...]  # quality reason codes, or "cuts_access" / a failure code
    mean_time_s: float | None
    group_mean_s: dict[str, float | None] = field(default_factory=dict)

    @classmethod
    def from_contract(cls, candidate: str, level: float, seed: int, scenario: dict) -> "RunSummary":
        """From a scenario entry in the comparison contract (what workers report)."""
        groups = scenario["groups"]
        return cls(
            candidate=candidate, level=level, seed=seed,
            passed=scenario["quality"]["passed"],
            reasons=tuple(r["code"] for r in scenario["quality"]["reasons"]),
            mean_time_s=groups[ALL_GROUPS]["mean_time_s"],
            group_mean_s={g: m["mean_time_s"] for g, m in groups.items() if g != ALL_GROUPS},
        )

    @classmethod
    def failed(cls, candidate: str, level: float, seed: int, reason: str) -> "RunSummary":
        """A run that produced no metrics (e.g. rejected by the access check)."""
        return cls(candidate, level, seed, False, (reason,), None, {})


@dataclass
class Verdict:
    """How one candidate came out. `valid` False means it can never be recommended."""

    name: str
    changes: int
    valid: bool
    why_invalid: list[str]
    out_of_range: list[str] = field(default_factory=list)  # runs where B itself failed: not used to judge
    compared_runs: int = 0  # runs where both the candidate and B passed
    faster_in_runs: int = 0  # of those, how many had a lower mean trip time than B
    mean_change_s: float | None = None
    worst_group_change_s: float | None = None
    worst_group: str | None = None
    dominated_by: str | None = None
    finalist_for: list[str] = field(default_factory=list)  # objective keys it is best at

    def objectives(self) -> tuple[float, float, int]:
        return (self.mean_change_s, self.worst_group_change_s, self.changes)


def judge(
    planned: list[Candidate],
    runs: list[RunSummary],
    levels: tuple[float, ...],
    seeds: tuple[int, ...],
) -> list[Verdict]:
    """Score every candidate against B and mark the non-dominated ones (steps 3-5)."""
    by_key = {(r.candidate, r.level, r.seed): r for r in runs}
    plan = [(level, seed) for level in levels for seed in seeds]
    # Where B itself fails (e.g. the network already jams at 1.2 x the
    # demand), the model is outside its working range: that run can't judge
    # a candidate either way. It is reported as out of range, not hidden.
    base_ok = [(lv, sd) for lv, sd in plan if (r := by_key.get((BASE, lv, sd))) is not None and r.passed]
    out_of_range = [f"traffic {lv:g}, seed {sd}" for lv, sd in plan if (lv, sd) not in base_ok]

    verdicts = []
    for candidate in planned:
        why = []
        for level, seed in base_ok:
            run = by_key.get((candidate.name, level, seed))
            if run is None:
                why.append(f"no result at traffic {level:g}, seed {seed}")
            elif not run.passed:
                why.append(f"traffic {level:g}, seed {seed}: {', '.join(run.reasons) or 'failed'}")
        verdict = Verdict(candidate.name, len(candidate.codes), valid=not why, why_invalid=why,
                          out_of_range=out_of_range)
        if not base_ok:
            verdict.valid = False
            verdict.why_invalid.append("B did not pass at any planned run, so there is nothing fair to compare with")
        if verdict.valid:
            _score(verdict, [by_key[(candidate.name, lv, sd)] for lv, sd in base_ok],
                   [by_key[(BASE, lv, sd)] for lv, sd in base_ok])
        verdicts.append(verdict)

    _mark_dominated(verdicts)
    _pick_finalists(verdicts)
    return verdicts


def _score(verdict: Verdict, mine: list[RunSummary], base: list[RunSummary]) -> None:
    verdict.compared_runs = len(mine)
    changes = [m.mean_time_s - b.mean_time_s for m, b in zip(mine, base)]
    verdict.mean_change_s = sum(changes) / len(changes)
    # Each run is paired with B at the same level and seed. Being faster in
    # only some pairs means the difference is within seed-to-seed noise.
    verdict.faster_in_runs = sum(c < 0 for c in changes)
    worst, worst_group = None, None
    for m, b in zip(mine, base):
        for group, value in m.group_mean_s.items():
            before = b.group_mean_s.get(group)
            if value is None or before is None:  # null is not 0: no arrivals, no change to claim
                continue
            change = value - before
            if worst is None or change > worst:
                worst, worst_group = change, group
    verdict.worst_group_change_s = worst if worst is not None else 0.0
    verdict.worst_group = worst_group


def _dominates(a: tuple, b: tuple) -> bool:
    return all(x <= y for x, y in zip(a, b)) and any(x < y for x, y in zip(a, b))


def _mark_dominated(verdicts: list[Verdict]) -> None:
    contenders = [v for v in verdicts if v.valid]
    doing_nothing = (0.0, 0.0, 0)  # B against itself
    for v in contenders:
        if _dominates(doing_nothing, v.objectives()):
            v.dominated_by = BASE
            continue
        for other in contenders:
            if other is not v and _dominates(other.objectives(), v.objectives()):
                v.dominated_by = other.name
                break


def _pick_finalists(verdicts: list[Verdict]) -> None:
    front = [v for v in verdicts if v.valid and v.dominated_by is None]
    chosen: list[Verdict] = []
    for index, key in enumerate(OBJECTIVE_LABELS):
        if not front:
            break
        best = min(front, key=lambda v: (v.objectives()[index], v.objectives(), v.name))
        best.finalist_for.append(key)
        if best not in chosen:
            chosen.append(best)
    del chosen[MAX_FINALISTS:]


def finalists(verdicts: list[Verdict]) -> list[Verdict]:
    return [v for v in verdicts if v.finalist_for]


def confirm(finalist_verdicts: list[Verdict], reruns: list[RunSummary]) -> dict[str, list[str]]:
    """Step 5: which finalists failed a rerun with more seeds, and why. Empty means all confirmed.

    `reruns` holds B's reruns too. As in `judge`, a rerun where B itself
    failed is out of the model's range and doesn't count against a finalist.
    """
    base_ok = {(r.level, r.seed) for r in reruns if r.candidate == BASE and r.passed}
    failures: dict[str, list[str]] = {}
    for verdict in finalist_verdicts:
        for run in reruns:
            if run.candidate == verdict.name and not run.passed and (run.level, run.seed) in base_ok:
                failures.setdefault(verdict.name, []).append(
                    f"traffic {run.level:g}, seed {run.seed}: {', '.join(run.reasons) or 'failed'}"
                )
    return failures
