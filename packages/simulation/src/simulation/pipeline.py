"""One scenario run: build network -> route trips -> simulate -> account (brief §7)."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .accounting import (
    ALL_GROUPS,
    GroupMetrics,
    classify,
    quality_reasons,
    summarize,
)
from .outputs import read_expected_trips, read_routed_ids, read_teleports, read_tripinfo
from .sumo import Sumo


@dataclass(frozen=True)
class NetworkSource:
    """Plain XML network plus the trip demand. Never edit generated .net.xml (brief §7)."""

    nodes: Path
    edges: Path
    trips: Path

    @classmethod
    def from_dir(cls, directory: Path) -> "NetworkSource":
        return cls(
            nodes=directory / "network.nod.xml",
            edges=directory / "network.edg.xml",
            trips=directory / "trips.xml",
        )

    def hashes(self) -> dict[str, str]:
        return {p.name: sha256(p) for p in (self.nodes, self.edges, self.trips)}


@dataclass(frozen=True)
class Scenario:
    key: str  # "A", "B", "C"
    label: str
    closed_edges: tuple[str, ...] = ()


@dataclass(frozen=True)
class SimulationSettings:
    end: float = 1800.0  # seconds of model time, not wall-clock time
    seed: int = 42


@dataclass
class ScenarioResult:
    scenario: Scenario
    metrics: dict[str, GroupMetrics]
    teleports: int
    unexpected_ids: list[str]
    quality_reasons: list[str]
    files: dict[str, str] = field(default_factory=dict)

    @property
    def quality_passed(self) -> bool:
        return not self.quality_reasons

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario.key,
            "label": self.scenario.label,
            "closed_edges": list(self.scenario.closed_edges),
            "metrics": {g: m.to_dict() for g, m in self.metrics.items()},
            "quality": {"passed": self.quality_passed, "reasons": self.quality_reasons},
            "teleports": self.teleports,
            "unexpected_trip_ids": self.unexpected_ids,
            "files": self.files,
        }


def run_scenario(
    sumo: Sumo,
    source: NetworkSource,
    scenario: Scenario,
    settings: SimulationSettings,
    out_dir: Path,
) -> ScenarioResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    # SUMO on Windows opens files through the ANSI code page, so absolute paths
    # with non-Latin characters (e.g. a Cyrillic project folder) break. Copy
    # the inputs next to the outputs and run every tool from out_dir with bare
    # file names. The run folder then also keeps exactly what went in.
    for path in (source.nodes, source.edges, source.trips):
        shutil.copyfile(path, out_dir / path.name)
    nodes, edges, trips = source.nodes.name, source.edges.name, source.trips.name
    net, routes = "network.net.xml", "routes.rou.xml"
    tripinfo, statistics = "tripinfo.xml", "statistics.xml"
    log = []

    netconvert_args = [
        "--node-files", nodes,
        "--edge-files", edges,
        "--output-file", net,
    ]
    if scenario.closed_edges:
        netconvert_args += ["--remove-edges.explicit", ",".join(scenario.closed_edges)]
    log.append(("netconvert", sumo.run("netconvert", netconvert_args, cwd=out_dir)))

    # --ignore-errors keeps going when a trip has no route; those trips are
    # absent from the output and are counted as unroutable, not dropped.
    log.append(("duarouter", sumo.run("duarouter", [
        "--net-file", net,
        "--route-files", trips,
        "--output-file", routes,
        "--ignore-errors",
        "--seed", str(settings.seed),
    ], cwd=out_dir)))

    log.append(("sumo", sumo.run("sumo", [
        "--net-file", net,
        "--route-files", routes,
        "--begin", "0",
        "--end", str(settings.end),
        "--seed", str(settings.seed),
        "--tripinfo-output", tripinfo,
        "--tripinfo-output.write-unfinished",
        "--tripinfo-output.write-undeparted",
        "--statistic-output", statistics,
        "--no-step-log",
    ], cwd=out_dir)))

    (out_dir / "tools.log").write_text(
        "".join(f"== {tool} ==\n{output}\n" for tool, output in log), encoding="utf-8"
    )

    expected = read_expected_trips(source.trips)
    outcomes, unexpected = classify(
        expected,
        read_routed_ids(out_dir / routes),
        read_tripinfo(out_dir / tripinfo),
        settings.end,
    )
    _write_outcomes_csv(out_dir / "trips.csv", outcomes)
    metrics = summarize(outcomes)
    teleports = read_teleports(out_dir / statistics)

    result = ScenarioResult(
        scenario=scenario,
        metrics=metrics,
        teleports=teleports,
        unexpected_ids=unexpected,
        quality_reasons=quality_reasons(metrics[ALL_GROUPS], teleports, unexpected),
        files={name: sha256(out_dir / name) for name in (net, routes, tripinfo, statistics)},
    )
    write_json(out_dir / "result.json", result.to_dict())
    return result


def _write_outcomes_csv(path: Path, outcomes) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["trip_id", "group", "status", "travel_time_s", "time_lower_bound_s"])
        for o in outcomes:
            writer.writerow([o.id, o.group, o.status, o.travel_time, o.time_lower_bound])


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
