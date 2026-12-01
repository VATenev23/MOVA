"""Results in the agreed comparison shape (packages/contracts/comparison.schema.json, v1).

One file holds every scenario, the comparisons against the baseline and,
when the network has a geo projection, per-street numbers for the map. The
web app reads it as a fixture now and from the API later.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import sumolib

from .accounting import ALL_GROUPS, GroupMetrics, compare_groups, quality_codes
from .emissions import EMISSIONS_EDGEDATA, co2_per_edge
from .pipeline import EDGEDATA, ScenarioResult, write_json
from . import transit as tr

SCHEMA_VERSION = 1
SCHEMA_FILE = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "comparison.schema.json"
DATA_LEVEL_CODES = {
    "synthetic fixture": "synthetic_fixture",
    "working model": "working_model",
    "validated": "validated",
}
CONTRACT_FILE = "comparison.v1.json"


def comparison_document(
    *,
    region_id: str,
    region_name: str,
    data_level: str,
    source: dict,
    end_s: float,
    results: dict[str, ScenarioResult],
    base: str = "A",
    streets: dict | None = None,
) -> dict:
    """Build the document. `source` holds run_id, engine_version,
    application_revision, created_at, input_hashes and seeds (schema `source`)."""
    document = {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": None,  # set by the API once experiments live in the database
        "region": {"id": region_id, "name": region_name},
        "data_level": DATA_LEVEL_CODES[data_level],
        "source": source,
        "simulation_window": {"begin_s": 0, "end_s": end_s},
        "scenarios": [scenario_entry(r) for r in results.values()],
        "comparisons": [
            {
                "base": base,
                "variant": key,
                "groups": {
                    group: _group_change(change, base, key)
                    for group, change in compare_groups(results[base].metrics, r.metrics).items()
                },
            }
            for key, r in results.items() if key != base
        ],
    }
    for comparison in document["comparisons"]:
        old, new = results[comparison["base"]].transit, results[comparison["variant"]].transit
        if old is not None and new is not None:
            comparison["transit"] = tr.compare(old, new)
    if streets is not None:
        document["streets"] = streets
    return document


def scenario_entry(result: ScenarioResult) -> dict:
    """One scenario in the contract shape (also what a worker reports per job)."""
    return {
        "key": result.scenario.key,
        "label": result.scenario.label,
        "closed_edges": list(result.scenario.closed_edges),
        "quality": {
            "passed": result.quality_passed,
            "teleports": result.teleports,
            "reasons": quality_codes(result.metrics[ALL_GROUPS], result.teleports, result.unexpected_ids)
            + tr.quality_codes(result.transit),
        },
        "groups": {group: _group_metrics(m) for group, m in result.metrics.items()},
        **({"emissions": result.emissions} if result.emissions else {}),
        **({"time_profile": result.time_profile} if result.time_profile else {}),
        **({"transit": result.transit} if result.transit is not None else {}),
    }


def _group_metrics(m: GroupMetrics) -> dict:
    return {
        "expected": m.expected,
        "arrived": m.arrived,
        "running": m.running,
        "not_departed": m.not_departed,
        "unroutable": m.unroutable,
        "missing": m.missing,
        "completion_rate": m.completion_rate,
        "mean_time_s": m.mean_time,
        "p90_time_s": m.p90_time,
        "total_time_s": m.total_time,
        "total_time_is_lower_bound": m.total_time_is_lower_bound,
    }


def _group_change(change: dict, base: str, variant: str) -> dict:
    if "only_in" in change:  # the group exists in one scenario only
        return {"only_in": base if change["only_in"] == "base" else variant}
    return {
        "completion_rate_change": change["completion_rate_change"],
        "mean_time_change_s": change["mean_time_change"],
        "mean_time_change_pct": change["mean_time_change_pct"],
        "p90_time_change_s": change["p90_time_change"],
        "same_trips_completed": change["same_trips_completed"],
    }


def street_features(net_file: Path, results: dict[str, ScenarioResult], run_dir: Path) -> dict | None:
    """One GeoJSON LineString per SUMO edge of `net_file`, in WGS84, with per-scenario numbers.

    `net_file` must be the network with every edge (the baseline). Numbers
    come from each scenario's edgeData:
    - vehicles: vehicles that drove on the edge (entered it or started on it);
    - mean_travel_time_s: SUMO's mean travel time over the edge, null when
      nobody drove on it (null is not 0).
    Returns None when the network has no geo projection (e.g. the toy fixture).
    """
    net = sumolib.net.readNet(str(net_file))
    if not net.hasGeoProj():
        return None
    per_scenario = {key: read_edgedata(run_dir / key / EDGEDATA, run_dir / key / EMISSIONS_EDGEDATA)
                    for key in results}
    features = []
    for edge in sorted(net.getEdges(), key=lambda e: e.getID()):
        edge_id = edge.getID()
        coordinates = [
            [round(lon, 7), round(lat, 7)]
            for lon, lat in (net.convertXY2LonLat(x, y) for x, y in edge.getShape())
        ]
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coordinates},
            "properties": {
                "edge_id": edge_id,
                "name": edge.getName() or None,
                "length_m": round(edge.getLength(), 1),
                "closed_in": [k for k, r in results.items() if edge_id in r.scenario.closed_edges],
                "scenarios": {
                    key: per_scenario[key].get(edge_id, {"vehicles": 0, "mean_travel_time_s": None})
                    for key in results
                },
            },
        })
    return {"type": "FeatureCollection", "features": features}


def read_edgedata(path: Path, emissions_path: Path | None = None) -> dict[str, dict]:
    """Per-edge numbers of one run: vehicles, mean travel time (null when nobody drove there)
    and, when the emissions edgeData exists, SUMO's CO2 estimate in kg."""
    co2 = co2_per_edge(emissions_path) if emissions_path else {}
    edges = {}
    for el in ET.parse(path).getroot().iter("edge"):
        a = el.attrib
        vehicles = int(a.get("entered", 0)) + int(a.get("departed", 0))
        travel_time = float(a["traveltime"]) if "traveltime" in a else None
        edges[a["id"]] = {
            "vehicles": vehicles,
            "mean_travel_time_s": round(travel_time, 2) if travel_time is not None and vehicles else None,
        }
        if a["id"] in co2:
            edges[a["id"]]["co2_kg"] = co2[a["id"]]
    return edges


def rule_problems(document: dict) -> list[str]:
    """The rules the schema can't express (packages/contracts/README.md). Empty means fine."""
    problems = []
    expected = set()
    for scenario in document["scenarios"]:
        key = scenario["key"]
        for group, m in scenario["groups"].items():
            counted = m["arrived"] + m["running"] + m["not_departed"] + m["unroutable"] + m["missing"]
            if counted != m["expected"]:
                problems.append(f"{key}/{group}: {counted} trips counted, {m['expected']} expected")
        profile = scenario.get("time_profile")
        if profile:
            everyone = scenario["groups"][ALL_GROUPS]
            if sum(b["departing"] for b in profile) != everyone["expected"]:
                problems.append(f"{key}: time_profile departing doesn't add up to the expected trips")
            if sum(b["arrived"] for b in profile) != everyone["arrived"]:
                problems.append(f"{key}: time_profile arrived doesn't add up to the arrived trips")
        quality = scenario["quality"]
        if quality["passed"] != (not quality["reasons"]):
            problems.append(f"{key}: quality.passed doesn't match its reasons")
        expected.add(scenario["groups"][ALL_GROUPS]["expected"])
    if len(expected) > 1:
        problems.append(f"scenarios have different trip demand: {sorted(expected)} expected trips")
    return problems + transit_problems(document)


def transit_problems(document: dict) -> list[str]:
    """Bus rules (decision 0005): counts add up, the same buses in every scenario, buses in all or none."""
    problems = []
    with_buses = [s for s in document["scenarios"] if "transit" in s]
    if with_buses and len(with_buses) != len(document["scenarios"]):
        keys = [s["key"] for s in with_buses]
        problems.append(f"transit only in {', '.join(keys)}: it must be in every scenario or in none")
    demand = {}
    for scenario in with_buses:
        key = scenario["key"]
        ids = [line["id"] for line in scenario["transit"]["lines"]]
        if len(ids) != len(set(ids)):
            problems.append(f"{key}: bus line ids repeat: {sorted(i for i in set(ids) if ids.count(i) > 1)}")
        line_ids = set(ids)
        stop_ids = {stop["id"] for line in scenario["transit"]["lines"] for stop in line["stops"]}
        mapped = {f["properties"]["id"]: f["properties"]["lines"] for f in scenario["transit"]["stops_geojson"]["features"]}
        if stop_ids - set(mapped):
            problems.append(f"{key}: stops missing from stops_geojson: {sorted(stop_ids - set(mapped))}")
        unknown = sorted({lid for lines in mapped.values() for lid in lines} - line_ids)
        if unknown:
            problems.append(f"{key}: stops_geojson names lines that don't exist: {unknown}")
        for line in scenario["transit"]["lines"]:
            b = line["buses"]
            counted = b["arrived"] + b["running"] + b["not_departed"] + b["unroutable"] + b["missing"]
            if counted != b["expected"]:
                problems.append(f"{key}/bus {line['id']}: {counted} buses counted, {b['expected']} expected")
            missed = sum(1 for stop in line["stops"] if not stop["served"])
            if missed != line["missed_stops"]:
                problems.append(f"{key}/bus {line['id']}: missed_stops is {line['missed_stops']}, {missed} stops not served")
        demand[key] = {line["id"]: line["buses"]["expected"] for line in scenario["transit"]["lines"]}
    if len({tuple(sorted(d.items())) for d in demand.values()}) > 1:
        problems.append(f"scenarios have different buses: {demand}")
    keys = {s["key"] for s in with_buses}
    for comparison in document["comparisons"]:
        name = f"comparison {comparison['variant']} vs {comparison['base']}"
        both = comparison["base"] in keys and comparison["variant"] in keys
        if both != ("transit" in comparison):
            problems.append(f"{name}: transit must be there exactly when both scenarios have buses")
        elif both and set(comparison["transit"]) != set(demand[comparison["base"]]) | set(demand[comparison["variant"]]):
            problems.append(f"{name}: transit must have exactly one entry per bus line")
    return problems


def write_comparison(path: Path, document: dict) -> None:
    """Write the document, refusing one that breaks the contract's rules."""
    problems = rule_problems(document)
    if problems:
        raise ValueError("comparison breaks the contract: " + "; ".join(problems))
    write_json(path, document)
