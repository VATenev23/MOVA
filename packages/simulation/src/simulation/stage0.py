"""Stage 0: the same trips on a toy network, baseline (A) vs one closed street (B).

Run from the repository root:
    python -m simulation.stage0

Proves the pipeline, not a traffic model of Burgas: the network and the
demand are synthetic (data level "synthetic fixture").
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .accounting import compare_groups
from .contract import CONTRACT_FILE, comparison_document, write_comparison
from .pipeline import (
    NetworkSource,
    Scenario,
    ScenarioResult,
    SimulationSettings,
    run_scenario,
    write_json,
)
from .sumo import Sumo

SCHEMA_VERSION = 1
DATA_LEVEL = "synthetic fixture"


def run_stage0(
    fixture_dir: Path,
    out_root: Path,
    closed_edge: str = "main_a",
    settings: SimulationSettings = SimulationSettings(),
    sumo: Sumo | None = None,
) -> tuple[Path, dict[str, ScenarioResult], dict]:
    sumo = sumo or Sumo.find()
    source = NetworkSource.from_dir(fixture_dir)
    created = datetime.now(timezone.utc)
    run_dir = out_root / created.strftime("%Y%m%dT%H%M%S%fZ")

    scenarios = [
        Scenario("A", "baseline"),
        Scenario("B", f"{closed_edge} closed, no other measures", (closed_edge,)),
    ]
    results = {
        s.key: run_scenario(sumo, source, s, settings, run_dir / s.key) for s in scenarios
    }
    comparison = {
        "base": "A",
        "variant": "B",
        "data_level": DATA_LEVEL,
        "groups": compare_groups(results["A"].metrics, results["B"].metrics),
    }
    write_json(run_dir / "comparison.json", comparison)
    engine_version, revision = sumo.version(), _git_revision()
    write_json(run_dir / "manifest.json", {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_dir.name,
        "created_at": created.isoformat(),
        "data_level": DATA_LEVEL,
        "engine_version": engine_version,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "application_revision": revision,
        "input_hashes": source.hashes(),
        "parameters": {
            "end_s": settings.end,
            "seed": settings.seed,
            "scenarios": [
                {"key": s.key, "label": s.label, "closed_edges": list(s.closed_edges)}
                for s in scenarios
            ],
        },
    })
    write_comparison(run_dir / CONTRACT_FILE, comparison_document(
        region_id=fixture_dir.name,
        region_name=f"{fixture_dir.name}: synthetic test network, not Burgas",
        data_level=DATA_LEVEL,
        source={
            "run_id": run_dir.name,
            "engine_version": engine_version,
            "application_revision": revision,
            "created_at": created.isoformat(),
            "input_hashes": source.hashes(),
            "seeds": {"demand": None, "routing": settings.seed, "simulation": settings.seed},
        },
        end_s=settings.end,
        results=results,
    ))
    return run_dir, results, comparison


def _git_revision() -> str | None:
    try:
        rev = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return f"{rev}{'-dirty' if dirty else ''}"


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def _fmt_s(delta: float | None) -> str:
    return "—" if delta is None else f"{delta:+.1f} s"


def print_report(
    run_dir: Path,
    results: dict[str, ScenarioResult],
    comparison: dict,
    title: str = "Stage 0 run",
    data_level: str = f"{DATA_LEVEL} (not Burgas traffic)",
) -> None:
    print(f"{title}: {run_dir}")
    print(f"Data level: {data_level}\n")
    width = max(11, *(len(g) + 2 for r in results.values() for g in r.metrics))
    header = f"{'scenario':<9}{'group':<{width}}{'expected':>9}{'arrived':>8}{'running':>8}" \
             f"{'not dep.':>9}{'no route':>9}{'missing':>8}{'mean s':>8}{'P90 s':>8}"
    print(header)
    print("-" * len(header))
    for key, result in results.items():
        for group, m in result.metrics.items():
            print(f"{key:<9}{group:<{width}}{m.expected:>9}{m.arrived:>8}{m.running:>8}"
                  f"{m.not_departed:>9}{m.unroutable:>9}{m.missing:>8}"
                  f"{_fmt(m.mean_time):>8}{_fmt(m.p90_time):>8}")
    print()
    for key, result in results.items():
        status = "passed" if result.quality_passed else "NOT recommendable: " + "; ".join(result.quality_reasons)
        print(f"Quality {key}: {status}")
    print_changes("B vs A", comparison)


def print_changes(title: str, comparison: dict) -> None:
    print(f"\n{title}:")
    for group, c in comparison["groups"].items():
        if "note" in c:
            print(f"  {group}: {c['note']}")
            continue
        same = "" if c["same_trips_completed"] else "  (different sets of completed trips — compare with care)"
        print(f"  {group}: mean {_fmt_s(c['mean_time_change'])}, "
              f"P90 {_fmt_s(c['p90_time_change'])}, "
              f"completion {c['completion_rate_change']:+.0%}{same}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fixture", type=Path, default=Path("data/fixtures/two-routes"))
    parser.add_argument("--out", type=Path, default=Path("runs/stage0"))
    parser.add_argument("--close", default="main_a", help="edge id closed in scenario B")
    parser.add_argument("--end", type=float, default=1800.0, help="model seconds")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    run_dir, results, comparison = run_stage0(
        args.fixture, args.out, args.close, SimulationSettings(args.end, args.seed)
    )
    print_report(run_dir, results, comparison)
    return 0


if __name__ == "__main__":
    sys.exit(main())
