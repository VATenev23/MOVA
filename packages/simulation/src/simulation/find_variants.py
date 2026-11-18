"""Run "Find variants" for a region on this computer, one simulation after another.

Run from the repository root:
    python -m simulation.find_variants data/regions/meden-rudnik

The same search the workers will run in parallel later (variants.py has the
rules). Stage 1 runs A, B and every candidate at each traffic level with one
seed; stage 2 reruns B and the finalists with more seeds. Everything goes to
runs/<region>-variants/<time>/, with variants.json as the summary.

Real map, assumed traffic: data level "working model". The finalists are
conditional scenarios for discussion, not a measured recommendation.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .access import AccessCutError
from .accounting import ALL_GROUPS
from .contract import DATA_LEVEL_CODES, scenario_entry
from .interventions import CATALOG_FILE, InterventionError, load_catalog
from .pipeline import NetworkSource, Scenario, ScenarioError, SimulationSettings, run_scenario, write_json
from .region import DATA_LEVEL, prepare_region
from .stage0 import _git_revision
from .sumo import Sumo
from .variants import (
    BASE,
    DEFAULT_LEVELS,
    OBJECTIVE_LABELS,
    Candidate,
    RunSummary,
    candidates,
    confirm,
    finalists,
    judge,
    scale_trips,
)

VARIANTS_FILE = "variants.json"
VARIANTS_SCHEMA = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "variants.schema.json"
STAGE1_SEED = 42
STAGE2_SEEDS = (43, 44)


def find_variants(
    region_dir: Path,
    out_root: Path,
    levels: tuple[float, ...] = DEFAULT_LEVELS,
    stage2_seeds: tuple[int, ...] = STAGE2_SEEDS,
    sumo: Sumo | None = None,
    log=print,
) -> tuple[Path, dict]:
    sumo = sumo or Sumo.find()
    region = json.loads((region_dir / "region.json").read_text(encoding="utf-8"))
    created = datetime.now(timezone.utc)
    run_dir = out_root / f"{region['id']}-variants" / created.strftime("%Y%m%dT%H%M%S%fZ")
    started = time.perf_counter()

    prepared = prepare_region(region_dir, region, sumo)
    catalog_data = json.loads((region_dir / CATALOG_FILE).read_text(encoding="utf-8"))
    catalog = load_catalog(region_dir / CATALOG_FILE)
    planned, rejected = candidates(catalog, catalog_data.get("pairs", []))
    log(f"{len(planned)} candidates, {len(rejected)} rejected before running; traffic levels {levels}")

    trips_by_level = {}
    for level in levels:
        path = run_dir / "trips" / f"trips_{round(level * 100):03d}.xml"
        path.parent.mkdir(parents=True, exist_ok=True)
        count = scale_trips(region_dir / "generated" / "trips.xml", path, level, region["demand"]["seed"])
        trips_by_level[level] = (path, count)

    street = region["closure"]["street"]
    end_s = region["simulation"]["end_s"]
    runs: list[RunSummary] = []

    def simulate(name: str, codes: tuple[str, ...], level: float, seed: int) -> RunSummary:
        if name == "A":
            scenario = Scenario("A", "baseline")
        elif name == BASE:
            scenario = Scenario("B", f"{street} closed, no other measures", tuple(prepared.closed))
        else:
            scenario = Scenario("C", f"{street} closed + {name}", tuple(prepared.closed), catalog.pick(list(codes)))
        source = NetworkSource(trips=trips_by_level[level][0], net=prepared.base_net)
        out_dir = run_dir / f"L{level:g}" / f"seed{seed}" / name
        try:
            result = run_scenario(sumo, source, scenario, SimulationSettings(end=end_s, seed=seed), out_dir)
        except AccessCutError as error:
            log(f"  {name} at {level:g}: rejected, {error}")
            return RunSummary.failed(name, level, seed, "cuts_access")
        except (ScenarioError, InterventionError) as error:
            log(f"  {name} at {level:g}: failed, {error}")
            return RunSummary.failed(name, level, seed, "invalid_scenario")
        summary = RunSummary.from_contract(name, level, seed, scenario_entry(result))
        status = "ok" if summary.passed else "NOT valid: " + ", ".join(summary.reasons)
        log(f"  {name:<10} traffic {level:<4g} seed {seed}: mean {summary.mean_time_s:.1f} s, {status}"
            if summary.mean_time_s is not None else f"  {name} traffic {level:g}: no arrivals, {status}")
        return summary

    log("Stage 1")
    for level in levels:
        for candidate in [Candidate(("A",)), Candidate((BASE,)), *planned]:
            codes = () if candidate.name in ("A", BASE) else candidate.codes
            runs.append(simulate(candidate.name, codes, level, STAGE1_SEED))
    stage1 = judge(planned, runs, levels, (STAGE1_SEED,))
    chosen = finalists(stage1)

    log(f"Stage 2: {len(chosen)} finalists and B, seeds {stage2_seeds}")
    reruns = []
    for level in levels:
        for seed in stage2_seeds:
            reruns.append(simulate(BASE, (), level, seed))
            for verdict in chosen:
                candidate = next(c for c in planned if c.name == verdict.name)
                reruns.append(simulate(candidate.name, candidate.codes, level, seed))
    failures = confirm(chosen, reruns)
    all_seeds = (STAGE1_SEED, *stage2_seeds)
    final = judge([c for c in planned if c.name in {v.name for v in chosen}],
                  runs + reruns, levels, all_seeds) if chosen else []

    summary = {
        "schema_version": 1,
        "experiment_id": None,  # set by the API once searches run on workers
        "run_id": run_dir.name,
        "created_at": created.isoformat(),
        "region": {"id": region["id"], "name": region["name"]},
        "data_level": DATA_LEVEL_CODES[DATA_LEVEL],
        "application_revision": _git_revision(),
        "engine_version": sumo.version(),
        "closure": {"street": street, "sumo_edges": prepared.closed},
        "traffic_levels": [
            {"level": level, "trips": count} for level, (_, count) in trips_by_level.items()
        ],
        "seeds": {"stage1": [STAGE1_SEED], "stage2": list(stage2_seeds), "demand": region["demand"]["seed"]},
        "candidates": [
            {"name": c.name, "interventions": [_item(catalog, code) for code in c.codes]} for c in planned
        ],
        "rejected_before_running": [{"name": r.name, "reason": r.reason} for r in rejected],
        "runs": [_run_dict(r) for r in runs + reruns],
        "stage1": [_verdict_dict(v) for v in stage1],
        "finalists": [
            {
                **_verdict_dict(v),
                "labels": [OBJECTIVE_LABELS[k] for k in next(s for s in stage1 if s.name == v.name).finalist_for],
                "confirmed": v.name not in failures,
                "rerun_failures": failures.get(v.name, []),
            }
            for v in final
        ],
        "objectives": {
            "mean_change_s": "mean trip time change against B, averaged over the compared runs (lower is better)",
            "worst_group_change_s": "largest mean time increase of any origin -> destination group against B",
            "changes": "number of interventions",
        },
        "limits": [
            "Routes are fixed before each run (duarouter, free-flow times). Items that only change delays "
            "(changes_routes false) may understate how many drivers would avoid them.",
            "Traffic is assumed (homes -> centre), not measured. Levels 0.8 / 1.2 scale that assumption.",
        ],
        "wall_time_s": round(time.perf_counter() - started, 1),
    }
    write_variants(run_dir / VARIANTS_FILE, summary)
    return run_dir, summary


def variant_problems(summary: dict) -> list[str]:
    """Rules the schema can't express (packages/contracts/README.md, variants). Empty means fine."""
    problems = []
    verdicts = {v["name"]: v for v in summary["stage1"]}
    for f in summary["finalists"]:
        first = verdicts.get(f["name"])
        if first is None or not first["valid"] or first["dominated_by"]:
            problems.append(f"finalist {f['name']} was not a valid, non-dominated candidate in stage 1")
        if f["confirmed"] and not f["valid"]:
            problems.append(f"finalist {f['name']} is marked confirmed but is not valid after the reruns")
    for v in summary["stage1"]:
        if not v["valid"] and v["mean_change_s"] is not None:
            problems.append(f"{v['name']} is invalid but has scores")
        if v["valid"] == bool(v["why_invalid"]):
            problems.append(f"{v['name']}: valid must be true exactly when why_invalid is empty")
    names = {c["name"] for c in summary["candidates"]}
    for run in summary["runs"]:
        if run["candidate"] not in names | {"A", "B"}:
            problems.append(f"run of unknown candidate {run['candidate']}")
    return problems


def write_variants(path: Path, summary: dict) -> None:
    """Write the search result, refusing one that breaks the rules above."""
    problems = variant_problems(summary)
    if problems:
        raise ValueError("variants result breaks the contract: " + "; ".join(problems))
    write_json(path, summary)


def _item(catalog, code: str) -> dict:
    item = catalog.items[code]
    return {"code": code, "id": item.id, "variant": item.variant, "label": item.label,
            "changes_routes": item.changes_routes}


def _run_dict(run: RunSummary) -> dict:
    return {"candidate": run.candidate, "level": run.level, "seed": run.seed, "passed": run.passed,
            "reasons": list(run.reasons), "mean_time_s": run.mean_time_s}


def _verdict_dict(v) -> dict:
    return {
        "name": v.name, "changes": v.changes, "valid": v.valid, "why_invalid": v.why_invalid,
        "out_of_range": v.out_of_range, "compared_runs": v.compared_runs, "faster_in_runs": v.faster_in_runs,
        "mean_change_s": v.mean_change_s,
        "worst_group_change_s": v.worst_group_change_s, "worst_group": v.worst_group,
        "dominated_by": v.dominated_by,
    }


def print_summary(run_dir: Path, summary: dict) -> None:
    print(f"\nFind variants: {run_dir}")
    print(f"Data level: {summary['data_level']} (real map, assumed traffic, not measured)")
    levels = ", ".join(f"{t['level']:g} ({t['trips']} trips)" for t in summary["traffic_levels"])
    print(f"Traffic levels: {levels}\n")
    print(f"{'candidate':<12}{'valid':<7}{'mean vs B':>11}{'worst group':>13}  verdict")
    for v in summary["stage1"]:
        mean = "—" if v["mean_change_s"] is None else f"{v['mean_change_s']:+.1f} s"
        worst = "—" if v["worst_group_change_s"] is None else f"{v['worst_group_change_s']:+.1f} s"
        if not v["valid"]:
            verdict = "never recommended: " + "; ".join(v["why_invalid"])[:80]
        elif v["dominated_by"]:
            verdict = f"dominated by {v['dominated_by']}"
        else:
            verdict = "finalist"
        print(f"{v['name']:<12}{'yes' if v['valid'] else 'no':<7}{mean:>11}{worst:>13}  {verdict}")
    for r in summary["rejected_before_running"]:
        print(f"{r['name']:<12}{'—':<7}{'':>11}{'':>13}  not run: {r['reason']}")
    out_of_range = summary["stage1"][0]["out_of_range"] if summary["stage1"] else []
    if out_of_range:
        print(f"\nOutside the model's working range (B itself fails there, so these runs judge no candidate): "
              f"{', '.join(out_of_range)}")
    print("\nFinalists after the reruns (all seeds):")
    if not summary["finalists"]:
        if any(v["valid"] for v in summary["stage1"]):
            print("  none: no valid candidate beats doing nothing (B)")
        else:
            print("  none: no candidate passed the quality check where B did")
    for f in summary["finalists"]:
        state = "confirmed" if f["confirmed"] else "DROPPED: " + "; ".join(f["rerun_failures"])
        print(f"  {f['name']}: mean {f['mean_change_s']:+.1f} s (faster than B in {f['faster_in_runs']} of "
              f"{f['compared_runs']} paired runs), worst group {f['worst_group_change_s']:+.1f} s "
              f"({f['worst_group']}), {f['changes']} change(s) — {', '.join(f['labels'])} — {state}")
        if f["faster_in_runs"] < f["compared_runs"]:
            print("    The gain is not in every paired run: it is within seed-to-seed variation.")
    print(f"\nWall time: {summary['wall_time_s']} s, {len(summary['runs'])} simulations")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("region", type=Path, nargs="?", default=Path("data/regions/meden-rudnik"))
    parser.add_argument("--out", type=Path, default=Path("runs"))
    parser.add_argument("--levels", type=float, nargs="+", default=list(DEFAULT_LEVELS))
    args = parser.parse_args(argv)
    run_dir, summary = find_variants(args.region, args.out, tuple(args.levels))
    print_summary(run_dir, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
