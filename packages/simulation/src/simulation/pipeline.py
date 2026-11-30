"""One scenario run: build network -> route trips -> simulate -> account (brief §7)."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import sumolib

from . import interventions as iv
from . import transit as tr
from .access import check_access
from . import emissions as em
from .accounting import (
    ALL_GROUPS,
    GroupMetrics,
    classify,
    quality_reasons,
    summarize,
    time_profile,
)
from .outputs import read_expected_trips, read_routed_ids, read_teleports, read_tripinfo
from .sumo import Sumo


EDGEDATA = "edgedata.xml"


class ScenarioError(ValueError):
    """The scenario asks for something the network doesn't have. The run stops."""


@dataclass(frozen=True)
class NetworkSource:
    """The network plus the trip demand. Never edit generated .net.xml (brief §7).

    The network is either plain XML (`nodes` + `edges`, like the toy fixture)
    or `net`, a network netconvert built from OpenStreetMap. Either way each
    scenario rebuilds it with netconvert, which applies the closures.
    """

    trips: Path
    nodes: Path | None = None
    edges: Path | None = None
    net: Path | None = None
    # Bus lines (decision 0005). None means buses are switched off: nothing changes.
    transit: Path | None = None

    def __post_init__(self):
        if (self.net is None) == (self.nodes is None or self.edges is None):
            raise ValueError("give either nodes + edges or net")

    @classmethod
    def from_dir(cls, directory: Path) -> "NetworkSource":
        return cls(
            nodes=directory / "network.nod.xml",
            edges=directory / "network.edg.xml",
            trips=directory / "trips.xml",
        )

    def files(self) -> list[Path]:
        return [p for p in (self.nodes, self.edges, self.net, self.trips, self.transit) if p is not None]

    def netconvert_inputs(self) -> list[str]:
        """netconvert options that read this network, with bare file names."""
        if self.net is not None:
            return ["--sumo-net-file", self.net.name]
        return ["--node-files", self.nodes.name, "--edge-files", self.edges.name]

    def hashes(self) -> dict[str, str]:
        return {p.name: sha256(p) for p in self.files()}

    def edge_ids(self) -> set[str]:
        """Every edge id in the network, read from the input files."""
        if self.net is not None:
            return {e.getID() for e in sumolib.net.readNet(str(self.net)).getEdges()}
        return {e.get("id") for e in ET.parse(self.edges).getroot().iter("edge")}


@dataclass(frozen=True)
class Scenario:
    key: str  # "A", "B", "C"
    label: str
    closed_edges: tuple[str, ...] = ()
    # Catalog items on top of the closure (scenario C, interventions.py).
    interventions: tuple[iv.Intervention, ...] = ()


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
    wall_time_s: float | None = None  # real seconds the whole run took (brief §16, 0B)
    patch: iv.Patch | None = None  # what the interventions changed, if there are any
    emissions: dict | None = None  # SUMO's CO2/fuel estimate (emissions.totals)
    time_profile: list[dict] = field(default_factory=list)  # trips by desired departure, 10-minute steps
    transit: dict | None = None  # the contract's bus block; None when buses are off

    @property
    def quality_passed(self) -> bool:
        return not self.quality_reasons

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario.key,
            "label": self.scenario.label,
            "closed_edges": list(self.scenario.closed_edges),
            "interventions": [
                {"code": i.code, "label": i.label, "changes_routes": i.changes_routes}
                for i in self.scenario.interventions
            ],
            "intervention_table": self.patch.table if self.patch else [],
            "metrics": {g: m.to_dict() for g, m in self.metrics.items()},
            "quality": {"passed": self.quality_passed, "reasons": self.quality_reasons},
            "teleports": self.teleports,
            "unexpected_trip_ids": self.unexpected_ids,
            "emissions": self.emissions,
            "time_profile": self.time_profile,
            "files": self.files,
            "wall_time_s": self.wall_time_s,
            **({"transit": self.transit} if self.transit is not None else {}),
        }


def run_scenario(
    sumo: Sumo,
    source: NetworkSource,
    scenario: Scenario,
    settings: SimulationSettings,
    out_dir: Path,
) -> ScenarioResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    # netconvert silently ignores unknown ids in --remove-edges.explicit, so a
    # typo would give a "closed" scenario with nothing closed. Refuse it.
    missing = sorted(set(scenario.closed_edges) - source.edge_ids()) if scenario.closed_edges else []
    if missing:
        raise ScenarioError(f"scenario {scenario.key}: closed edges not in the network: {', '.join(missing)}")
    # SUMO on Windows opens files through the ANSI code page, so absolute paths
    # with non-Latin characters (e.g. a Cyrillic project folder) break. Copy
    # the inputs next to the outputs and run every tool from out_dir with bare
    # file names. The run folder then also keeps exactly what went in.
    started = time.perf_counter()
    for path in source.files():
        shutil.copyfile(path, out_dir / path.name)
    trips = source.trips.name
    net, routes = "scenario.net.xml", "routes.rou.xml"
    tripinfo, statistics = "tripinfo.xml", "statistics.xml"
    log = []

    # Interventions are resolved against the network with the closure in it,
    # so the closure first goes into closed.net.xml and the patches on top.
    patch = None
    first = "closed.net.xml" if scenario.interventions else net
    netconvert_args = [*source.netconvert_inputs(), "--output-file", first]
    if scenario.closed_edges:
        netconvert_args += ["--remove-edges.explicit", ",".join(scenario.closed_edges)]
    log.append(("netconvert", sumo.run("netconvert", netconvert_args, cwd=out_dir)))
    additional = ["edgedata.add.xml"]
    if scenario.interventions:
        closed = _read_net(out_dir / first)
        patch = iv.resolve(closed, scenario.interventions)
        log.append(("netconvert (interventions)", sumo.run("netconvert", [
            "--sumo-net-file", first,
            *patch.netconvert_args(out_dir),
            "--output-file", net,
        ], cwd=out_dir)))
        patched = _read_net(out_dir / net)
        iv.check_network(closed, patched, patch)
        # Rule 4 (decision 0002): no intervention may cut anyone off. Checked
        # before routing, so a rejected candidate costs no simulation time.
        check_access(closed, patched, source.trips)
        additional += iv.write_lights(patched, patch, out_dir)
        write_json(out_dir / iv.TABLE_FILE, {
            "interventions": [i.code for i in scenario.interventions],
            "table": patch.table,
        })

    # --ignore-errors keeps going when a trip has no route; those trips are
    # absent from the output and are counted as unroutable, not dropped.
    route_files, router_extra, buses = trips, [], None
    if source.transit is not None:
        # Same buses at the same times in every scenario; stops the network can't reach are left out and reported.
        transit = tr.load(source.transit)
        scenario_net = _read_net(out_dir / net)
        # Stops and line ends are found once on the unchanged network, so a closure
        # can't silently move them to another street (decision 0005).
        base_net = _read_net(out_dir / _base_net(sumo, source, out_dir))
        resolved = tr.resolve(base_net, transit)
        base_plans = {line.id: tr.plan_line(base_net, line, resolved) for line in transit.lines}
        plans, buses, bus_expected = tr.write_inputs(scenario_net, transit, resolved, settings.end, out_dir)
        route_files = f"{trips},{tr.TRIPS_FILE}"
        router_extra = ["--additional-files", tr.STOPS_FILE]
        additional.append(tr.STOPS_FILE)
    log.append(("duarouter", sumo.run("duarouter", [
        "--net-file", net,
        "--route-files", route_files,
        *router_extra,
        "--output-file", routes,
        "--ignore-errors",
        "--seed", str(settings.seed),
    ], cwd=out_dir)))

    # Per-street numbers for the whole run (vehicles, travel time, time loss) and SUMO's CO2 per street.
    # With buses on, the street numbers stay cars only, like every other car number.
    cars_only = tr.CAR_VTYPE if buses is not None else None
    only = f' vTypes="{cars_only}"' if cars_only else ""
    (out_dir / "edgedata.add.xml").write_text(
        f'<additional><edgeData id="whole_run" file="{EDGEDATA}" excludeEmpty="true"{only}/>'
        f'{em.edgedata_definition(cars_only)}</additional>\n',
        encoding="utf-8",
    )
    log.append(("sumo", sumo.run("sumo", [
        "--net-file", net,
        "--route-files", routes,
        "--additional-files", ",".join(additional),
        "--begin", "0",
        "--end", str(settings.end),
        "--seed", str(settings.seed),
        "--tripinfo-output", tripinfo,
        "--tripinfo-output.write-unfinished",
        "--tripinfo-output.write-undeparted",
        "--statistic-output", statistics,
        *em.SUMO_OPTIONS,  # measures only: it doesn't change how anyone drives
        "--no-step-log",
    ], cwd=out_dir)))

    (out_dir / "tools.log").write_text(
        "".join(f"== {tool} ==\n{output}\n" for tool, output in log), encoding="utf-8"
    )
    if patch is not None:
        iv.check_lights(patch, out_dir)

    expected = read_expected_trips(source.trips)
    routed_ids = read_routed_ids(out_dir / routes)
    records = read_tripinfo(out_dir / tripinfo)
    transit_block = None
    if buses is not None:
        # Buses are accounted for separately, so the car numbers stay cars only.
        bus_ids = {b.id for b in buses}
        transit_block = tr.results(transit, plans, base_plans, bus_expected, routed_ids, records,
                                   settings.end, scenario_net)
        records = [r for r in records if r.id not in bus_ids]
    outcomes, unexpected = classify(expected, routed_ids, records, settings.end)
    _write_outcomes_csv(out_dir / "trips.csv", outcomes)
    metrics = summarize(outcomes)
    teleports = read_teleports(out_dir / statistics)

    everyone = metrics[ALL_GROUPS]
    result = ScenarioResult(
        scenario=scenario,
        metrics=metrics,
        teleports=teleports,
        unexpected_ids=unexpected,
        quality_reasons=quality_reasons(everyone, teleports, unexpected) + tr.quality_reasons(transit_block),
        files={name: sha256(out_dir / name)
               for name in (net, routes, tripinfo, statistics, EDGEDATA, em.EMISSIONS_EDGEDATA,
                            *((tr.STOPS_FILE, tr.TRIPS_FILE) if buses is not None else ()))},
        wall_time_s=round(time.perf_counter() - started, 2),
        patch=patch,
        emissions=em.totals(out_dir / tripinfo, everyone.arrived == everyone.expected, teleports,
                            exclude=frozenset(b.id for b in buses or ())),
        time_profile=time_profile(expected, outcomes),
        transit=transit_block,
    )
    write_json(out_dir / "result.json", result.to_dict())
    return result


def _base_net(sumo: Sumo, source: NetworkSource, out_dir: Path) -> str:
    """The network without the scenario's changes: the reference for a bus line's detour."""
    if source.net is not None:
        return source.net.name
    name = "transit-base.net.xml"
    sumo.run("netconvert", [*source.netconvert_inputs(), "--output-file", name], cwd=out_dir)
    return name


def _write_outcomes_csv(path: Path, outcomes) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["trip_id", "group", "status", "travel_time_s", "time_lower_bound_s"])
        for o in outcomes:
            writer.writerow([o.id, o.group, o.status, o.travel_time, o.time_lower_bound])


def _read_net(path: Path) -> sumolib.net.Net:
    return sumolib.net.readNet(str(path), withConnections=True, withPrograms=True)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
