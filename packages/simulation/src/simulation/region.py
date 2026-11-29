"""A real network: build a region from OpenStreetMap, then run A (baseline) vs B (closure).

Run from the repository root:
    python -m simulation.region data/regions/meden-rudnik
    python -m simulation.region data/regions/meden-rudnik --intervention C1a --intervention C4

Steps (brief §16, stage 0B):
1. Download the OSM extract from region.json once (raw/, not committed).
2. Convert the study area with netconvert (generated/, not committed).
3. Find the SUMO edges of the closed OSM way: an explicit table (brief §7).
4. Build the assumed morning demand (osm_demand.py) and write the trips.
5. Run A and B with identical trips and account for every trip.
6. With --intervention: also run C, which is B plus catalog items from
   interventions.json (interventions.py), and compare C with B (brief §4).

Real map, assumed traffic: data level "working model". Nothing here is a
measurement of Burgas traffic.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import sumolib

from .accounting import compare_groups
from .contract import CONTRACT_FILE, comparison_document, street_features, write_comparison
from .interventions import CATALOG_FILE, load_catalog
from .netlookup import edges_of_way, junction
from .osm_demand import BBox, read_osm, study_area_flows
from .pipeline import NetworkSource, Scenario, SimulationSettings, run_scenario, sha256, write_json
from .stage0 import _git_revision, print_changes, print_report
from .sumo import Sumo

SCHEMA_VERSION = 1
DATA_LEVEL = "working model"
OSM_MAP_API = "https://api.openstreetmap.org/api/0.6/map?bbox={west},{south},{east},{north}"
OVERPASS_API = "https://overpass-api.de/api/interpreter"
USER_AGENT = "MOVA student project (github.com/VATenev23/MOVA)"
# Overpass is a free shared service and answers 429/502/503/504 when busy: wait and ask again.
OVERPASS_RETRY_WAIT_S = (20, 60, 120)

# Roads cars use to get through the area. Service roads and parking aisles are
# left out: they add many short dead ends that the first model doesn't need.
ROAD_TYPES = [
    "highway.primary", "highway.primary_link",
    "highway.secondary", "highway.secondary_link",
    "highway.tertiary", "highway.tertiary_link",
    "highway.unclassified", "highway.residential", "highway.living_street",
]
# Options from the SUMO Scenario Guide for OSM imports. They guess junctions,
# roundabouts and traffic lights; every guess still has to be checked on site.
NETCONVERT_OSM_OPTIONS = [
    "--geometry.remove",
    "--roundabouts.guess",
    "--ramps.guess",
    "--junctions.join",
    "--tls.guess-signals",
    "--tls.discard-simple",
    "--tls.join",
    "--remove-edges.isolated",
    "--output.street-names",
    "--output.original-names",
]
ORIGIN_SEARCH_M = 150  # how far a building may be from the road it starts on
TYPE_FILE = Path(__file__).resolve().parents[4] / "data" / "sumo" / "bg-urban.typ.xml"


@dataclass(frozen=True)
class BoundaryNode:
    """A dead end of the clipped network, where trips enter or leave the area."""

    id: str
    entry_edge: str | None  # edge driving into the area from here
    exit_edge: str | None  # edge leaving the area to here
    label: str  # street name and side, e.g. "Георги Попаянов N"


def fetch_osm(region: dict, raw_dir: Path) -> Path:
    """Download the OSM extract and record where it came from.

    With `osm_extract.snapshot` in region.json (an ISO time), the map is
    fetched **as it was at that moment** through Overpass, so every machine
    gets the same input and the same results (#97: an OSM edit on 11 Nov
    broke network-fixes.json for fresh downloads). Without it, today's map
    comes from the OSM API.
    """
    box = region["osm_extract"]["bbox_wgs84"]
    snapshot = region["osm_extract"].get("snapshot")
    if snapshot:
        source = f"{OVERPASS_API} as of {snapshot}"
        data = _with_bounds(_overpass(overpass_query(box, snapshot)), box)
    else:
        source = OSM_MAP_API.format(**box)
        request = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
    raw_dir.mkdir(parents=True, exist_ok=True)
    osm = raw_dir / "osm.xml"
    osm.write_bytes(data)
    write_json(raw_dir / "osm.json", {
        "source": source,
        "snapshot": snapshot,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": sha256(osm),
        "license": "© OpenStreetMap contributors, ODbL 1.0",
    })
    return osm


def overpass_query(box: dict, snapshot: str) -> str:
    """The OSM API "map" call, as Overpass QL at a past moment.

    Nodes in the box, the ways that use them with all their nodes, and the
    relations that use any of those. Checked on 29 Nov against the 5 Nov API
    download: the same nodes and ways (ids and versions), the same network,
    trips and results. The API also returns some parent relations (route
    networks, boundaries, a few turn restrictions outside the study area);
    they change nothing in the network.
    """
    bbox = f"{box['south']},{box['west']},{box['north']},{box['east']}"
    return (
        f'[out:xml][timeout:180][date:"{snapshot}"];\n'
        f"(node({bbox}););\n"
        "(._; way(bn););\n"
        "(._; node(w););\n"
        "(._; rel(bn); rel(bw););\n"
        "out meta;"
    )


def _overpass(query: str) -> bytes:
    body = urllib.parse.urlencode({"data": query}).encode()
    for wait in (*OVERPASS_RETRY_WAIT_S, None):
        request = urllib.request.Request(OVERPASS_API, data=body, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 502, 503, 504) or wait is None:
                raise
            print(f"Overpass is busy (HTTP {error.code}); trying again in {wait} s ...")
        except TimeoutError:
            if wait is None:
                raise
            print(f"Overpass timed out; trying again in {wait} s ...")
        time.sleep(wait)
    raise AssertionError("unreachable")


def _with_bounds(data: bytes, box: dict) -> bytes:
    """Add the <bounds> element that the OSM API includes and Overpass doesn't (osm_demand reads it)."""
    bounds = (f'<bounds minlat="{box["south"]:.7f}" minlon="{box["west"]:.7f}" '
              f'maxlat="{box["north"]:.7f}" maxlon="{box["east"]:.7f}"/>').encode()
    if b"<bounds" in data:
        return data
    start = data.index(b"<osm ")  # right after the root element's opening tag
    end = data.index(b">", start) + 1
    return data[:end] + b"\n  " + bounds + data[end:]


def build_network(sumo: Sumo, region_dir: Path, region: dict, fixes: dict) -> Path:
    """netconvert the study area out of the OSM extract, then apply network-fixes.json.

    Writes generated/osm.net.xml (the plain import) and generated/base.net.xml
    (with fixes), plus the netconvert output in generated/netconvert.log.
    """
    box = region["study_area"]["bbox_wgs84"]
    (region_dir / "generated").mkdir(exist_ok=True)
    # Relative ASCII paths with cwd=region_dir: SUMO can't open absolute
    # paths with Cyrillic characters on Windows (see AGENTS.md).
    types = Path(os.path.relpath(TYPE_FILE, region_dir)).as_posix()
    log = [sumo.run("netconvert", [
        "--osm-files", "raw/osm.xml",
        "--type-files", types,
        "--keep-edges.by-type", ",".join(ROAD_TYPES),
        "--keep-edges.in-geo-boundary", f"{box['west']},{box['south']},{box['east']},{box['north']}",
        *NETCONVERT_OSM_OPTIONS,
        "--output-file", "generated/osm.net.xml",
    ], cwd=region_dir)]

    imported = sumolib.net.readNet(str(region_dir / "generated" / "osm.net.xml"))
    removed = [
        edge for fix in fixes["remove_osm_ways"] for way in fix["ways"]
        for edge in edges_of_way(imported, way)
    ]
    # Lane changes go in as a plain XML edge patch that netconvert applies.
    # Fixes name OSM nodes, not edge ids: netconvert renumbers <way>#<n>
    # whenever the import changes.
    patch = ET.Element("edges")
    for fix in fixes["set_lanes"]:
        nodes = set(fix["between_osm_nodes"])
        edges = [
            e for e in edges_of_way(imported, fix["osm_way"])
            if {imported.getEdge(e).getFromNode().getID(), imported.getEdge(e).getToNode().getID()} <= nodes
        ]
        if not edges:
            raise ValueError(f"set_lanes: no edge of OSM way {fix['osm_way']} between {sorted(nodes)}")
        for edge in edges:
            ET.SubElement(patch, "edge", {"id": edge, "numLanes": str(fix["lanes"])})
    ET.ElementTree(patch).write(region_dir / "generated" / "fixes.edg.xml", encoding="utf-8")
    # Traffic lights the import dropped (--tls.discard-simple removes pedestrian
    # signals, and sometimes a real junction light with them): a node patch.
    lights = ET.Element("nodes")
    light_ids = []
    for fix in fixes.get("add_traffic_lights", []):
        node = junction(imported, fix["osm_node"])
        if node.getType().startswith("traffic_light"):
            raise ValueError(f"add_traffic_lights: {node.getID()} is already a traffic light; drop the fix")
        ET.SubElement(lights, "node", {"id": node.getID(), "type": "traffic_light", "tlType": fix.get("tl_type", "actuated")})
        light_ids.append(node.getID())
    ET.ElementTree(lights).write(region_dir / "generated" / "fixes.nod.xml", encoding="utf-8")
    log.append(sumo.run("netconvert", [
        "--sumo-net-file", "generated/osm.net.xml",
        "--edge-files", "generated/fixes.edg.xml",
        "--node-files", "generated/fixes.nod.xml",
        "--remove-edges.explicit", ",".join(removed),
        "--output-file", "generated/base.net.xml",
    ], cwd=region_dir))
    (region_dir / "generated" / "netconvert.log").write_text("\n".join(log), encoding="utf-8")
    fixed = sumolib.net.readNet(str(region_dir / "generated" / "base.net.xml"))
    for node_id in light_ids:  # netconvert ignores a patch it can't apply; check it took
        if not fixed.getNode(node_id).getType().startswith("traffic_light"):
            raise ValueError(f"add_traffic_lights: {node_id} did not become a traffic light")
    return region_dir / "generated" / "base.net.xml"


def boundary_nodes(net: sumolib.net.Net, study: BBox) -> dict[str, BoundaryNode]:
    nodes = {}
    for node in net.getNodes():
        incoming, outgoing = node.getIncoming(), node.getOutgoing()
        neighbours = {e.getFromNode().getID() for e in incoming} | {e.getToNode().getID() for e in outgoing}
        if len(neighbours) != 1:
            continue
        if not node.getID().isdigit():
            raise ValueError(f"boundary node {node.getID()} is not an OSM node id")
        edge = (incoming or outgoing)[0]
        lon, lat = net.convertXY2LonLat(*node.getCoord())
        nodes[node.getID()] = BoundaryNode(
            id=node.getID(),
            entry_edge=outgoing[0].getID() if outgoing else None,
            exit_edge=incoming[0].getID() if incoming else None,
            label=f"{edge.getName() or 'unnamed'} {_side(lat, lon, study)}",
        )
    return nodes


def _side(lat: float, lon: float, box: BBox) -> str:
    distances = {"S": abs(lat - box.south), "N": abs(lat - box.north),
                 "W": abs(lon - box.west) * 0.74, "E": abs(lon - box.east) * 0.74}
    return min(distances, key=distances.get)


def write_trips(
    net: sumolib.net.Net,
    region_dir: Path,
    region: dict,
    closed: list[str],
) -> dict:
    """Write generated/trips.xml from the assumed demand. Returns a summary in which every home is counted."""
    study = BBox(**region["study_area"]["bbox_wgs84"])
    demand = region["demand"]
    graph, buildings, extract = read_osm(region_dir / "raw" / "osm.xml")
    boundary = boundary_nodes(net, study)
    centre = (demand["centre_wgs84"]["lat"], demand["centre_wgs84"]["lon"])
    summary = study_area_flows(graph, buildings, extract, study, set(boundary), centre)

    # Homes per (from edge, to edge, group). Trips never start on a closed edge,
    # so A and B ask for exactly the same trips (brief §7, honest comparison).
    homes_by_od: dict[tuple[str, str, str], float] = defaultdict(float)
    no_road = no_entry = no_exit = 0.0
    for flow in summary.flows:
        exit_node = boundary[flow.destination_node]
        if exit_node.exit_edge is None:
            no_exit += flow.homes
            continue
        if flow.origin_point is not None:
            start = _nearest_edge(net, flow.origin_point, set(closed))
            if start is None:
                no_road += flow.homes
                continue
            origin_label = "inside"
        else:
            entry_node = boundary[flow.origin_node]
            start, origin_label = entry_node.entry_edge, entry_node.label
            if start is None:
                no_entry += flow.homes
                continue
        homes_by_od[(start, exit_node.exit_edge, f"{origin_label}->{exit_node.label}")] += flow.homes

    # A trip with no path in the baseline network is a demand-building
    # problem (e.g. its OSM route leaves the clipped area and comes back), not
    # an effect of the closure. Leave it out, but count its homes.
    no_path = 0.0
    for od in list(homes_by_od):
        path, _ = net.getShortestPath(net.getEdge(od[0]), net.getEdge(od[1]), vClass="passenger")
        if path is None:
            no_path += homes_by_od.pop(od)

    hours = (demand["depart_end_s"] - demand["depart_begin_s"]) / 3600
    counts = _round_preserving_total(
        {od: homes * demand["car_trips_per_home_per_hour"] * hours for od, homes in homes_by_od.items()}
    )
    rng = random.Random(demand["seed"])
    trips = [
        (round(rng.uniform(demand["depart_begin_s"], demand["depart_end_s"]), 1), od)
        for od, n in sorted(counts.items()) for _ in range(n)
    ]
    trips.sort(key=lambda t: t[0])  # SUMO reads trips in departure order

    root = ET.Element("routes")
    for i, (depart, (start, end, group)) in enumerate(trips):
        trip = ET.SubElement(root, "trip", {
            "id": f"t{i:05d}", "depart": f"{depart:.1f}", "from": start, "to": end,
            "departLane": "best", "departSpeed": "max",
        })
        ET.SubElement(trip, "param", {"key": "group", "value": group})
    ET.indent(root)
    ET.ElementTree(root).write(region_dir / "generated" / "trips.xml", encoding="utf-8", xml_declaration=True)

    trips_per_group: dict[str, int] = defaultdict(int)
    for (_, _, group), n in counts.items():
        trips_per_group[group] += n
    return {
        "status": demand["status"],
        "homes": {
            "total_in_extract": round(summary.homes_total),
            "simulated": round(sum(homes_by_od.values())),
            "route_misses_study_area": round(summary.homes_outside_routes),
            "no_route_to_centre": round(summary.homes_unrouted),
            "no_road_within_m": {str(ORIGIN_SEARCH_M): round(no_road)},
            "boundary_without_entry_edge": round(no_entry),
            "boundary_without_exit_edge": round(no_exit),
            "no_path_in_baseline_network": round(no_path),
        },
        "trips": len(trips),
        "trips_per_group": dict(sorted(trips_per_group.items(), key=lambda kv: -kv[1])),
    }


def _nearest_edge(net: sumolib.net.Net, point: tuple[float, float], excluded: set[str]) -> str | None:
    x, y = net.convertLonLat2XY(point[1], point[0])
    candidates = [
        (distance, edge.getID())
        for edge, distance in net.getNeighboringEdges(x, y, ORIGIN_SEARCH_M)
        if edge.allows("passenger") and edge.getID() not in excluded
    ]
    return min(candidates)[1] if candidates else None


def _round_preserving_total(values: dict) -> dict:
    """Round to whole trips so the total stays the rounded sum (largest remainder)."""
    floors = {k: int(v) for k, v in values.items()}
    missing = round(sum(values.values())) - sum(floors.values())
    by_remainder = sorted(values, key=lambda k: values[k] - floors[k], reverse=True)
    for key in by_remainder[:missing]:
        floors[key] += 1
    return {k: n for k, n in floors.items() if n}


@dataclass
class PreparedRegion:
    """Everything a run needs before the first scenario: network, closure and demand."""

    osm_source: dict
    fixes: dict
    base_net: Path  # generated/base.net.xml
    net: sumolib.net.Net
    closed: list[str]  # SUMO edges of the closed OSM way
    demand: dict  # summary in which every home is counted (generated/trips.xml is written)


def prepare_region(region_dir: Path, region: dict, sumo: Sumo, refetch: bool = False) -> PreparedRegion:
    """Steps 1-4 of the module docstring: download once, build the network, find the closure, write the trips."""
    if refetch or not (region_dir / "raw" / "osm.xml").exists():
        print(f"Downloading OpenStreetMap data for {region['id']} ...")
        fetch_osm(region, region_dir / "raw")
    osm_source = json.loads((region_dir / "raw" / "osm.json").read_text(encoding="utf-8"))
    fixes = json.loads((region_dir / "network-fixes.json").read_text(encoding="utf-8"))
    base_net = build_network(sumo, region_dir, region, fixes)
    net = sumolib.net.readNet(str(base_net))
    closed = edges_of_way(net, region["closure"]["osm_way"])
    demand = write_trips(net, region_dir, region, closed)
    return PreparedRegion(osm_source, fixes, base_net, net, closed, demand)


def run_region(
    region_dir: Path,
    out_root: Path,
    sumo: Sumo | None = None,
    refetch: bool = False,
    trips_per_home_hour: float | None = None,
    intervention_codes: list[str] | None = None,
):
    sumo = sumo or Sumo.find()
    region = json.loads((region_dir / "region.json").read_text(encoding="utf-8"))
    # Check the picked items before spending time on the network.
    picked = load_catalog(region_dir / CATALOG_FILE).pick(intervention_codes) if intervention_codes else ()
    if trips_per_home_hour is not None:
        # Demand sensitivity runs (brief §3.3); the manifest records the value used.
        region["demand"]["car_trips_per_home_per_hour"] = trips_per_home_hour
    created = datetime.now(timezone.utc)
    run_dir = out_root / region["id"] / created.strftime("%Y%m%dT%H%M%S%fZ")
    timings = {}

    started = time.perf_counter()
    prepared = prepare_region(region_dir, region, sumo, refetch)
    osm_source, fixes, base_net = prepared.osm_source, prepared.fixes, prepared.base_net
    net, closed, demand = prepared.net, prepared.closed, prepared.demand
    timings["build_s"] = round(time.perf_counter() - started, 2)

    source = NetworkSource(trips=region_dir / "generated" / "trips.xml", net=base_net)
    settings = SimulationSettings(end=region["simulation"]["end_s"], seed=region["simulation"]["seed"])
    street = region["closure"]["street"]
    scenarios = [
        Scenario("A", "baseline"),
        Scenario("B", f"{street} closed, no other measures", tuple(closed)),
    ]
    if picked:
        codes = " + ".join(i.code for i in picked)
        scenarios.append(Scenario("C", f"{street} closed + {codes}", tuple(closed), picked))
    results = {s.key: run_scenario(sumo, source, s, settings, run_dir / s.key) for s in scenarios}
    for key, result in results.items():
        timings[f"scenario_{key}_s"] = result.wall_time_s

    comparison = {
        "base": "A",
        "variant": "B",
        "data_level": DATA_LEVEL,
        "groups": compare_groups(results["A"].metrics, results["B"].metrics),
    }
    write_json(run_dir / "comparison.json", comparison)
    comparison_c = None
    if "C" in results:
        # A variant is judged against the closure, not the baseline (brief §4).
        comparison_c = {
            "base": "B",
            "variant": "C",
            "data_level": DATA_LEVEL,
            "groups": compare_groups(results["B"].metrics, results["C"].metrics),
        }
        write_json(run_dir / "comparison.B-C.json", comparison_c)
    write_json(run_dir / "demand.json", demand)
    engine_version, revision = sumo.version(), _git_revision()
    input_hashes = {
        **source.hashes(),
        TYPE_FILE.name: sha256(TYPE_FILE),
        "osm.xml": osm_source["sha256"],
    }
    if picked:
        input_hashes[CATALOG_FILE] = sha256(region_dir / CATALOG_FILE)
    write_json(run_dir / "manifest.json", {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_dir.name,
        "created_at": created.isoformat(),
        "region": region["id"],
        "data_level": DATA_LEVEL,
        "engine_version": engine_version,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "application_revision": revision,
        "osm_source": osm_source,
        "input_hashes": input_hashes,
        "network_fixes": fixes,
        "closure": {"osm_way": region["closure"]["osm_way"], "street": street, "sumo_edges": closed},
        "parameters": {
            "end_s": settings.end,
            "seed": settings.seed,
            "demand": region["demand"],
            "scenarios": [
                {"key": s.key, "label": s.label, "closed_edges": list(s.closed_edges),
                 "interventions": [i.code for i in s.interventions]}
                for s in scenarios
            ],
        },
        "interventions": {
            key: {"table": r.patch.table, "contract_items": r.patch.contract_items(net)}
            for key, r in results.items() if r.patch
        },
        "timings_s": timings,
    })
    ab_results = {k: r for k, r in results.items() if k in ("A", "B")}
    write_comparison(run_dir / CONTRACT_FILE, comparison_document(
        region_id=region["id"],
        region_name=region["name"],
        data_level=DATA_LEVEL,
        source={
            "run_id": run_dir.name,
            "engine_version": engine_version,
            "application_revision": revision,
            "created_at": created.isoformat(),
            "input_hashes": input_hashes,
            "seeds": {
                "demand": region["demand"]["seed"],
                "routing": settings.seed,
                "simulation": settings.seed,
            },
        },
        end_s=settings.end,
        # C waits for the scenario C contract (#52, interventions + B -> C);
        # until then the file the web app reads holds A and B only.
        results=ab_results,
        streets=street_features(run_dir / "A" / "scenario.net.xml", ab_results, run_dir),
    ))
    return run_dir, results, comparison, demand, timings, comparison_c


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("region", type=Path, nargs="?", default=Path("data/regions/meden-rudnik"))
    parser.add_argument("--out", type=Path, default=Path("runs"))
    parser.add_argument("--refetch", action="store_true", help="download the OSM extract again")
    parser.add_argument("--trips-per-home-hour", type=float,
                        help="override the assumed demand level from region.json")
    parser.add_argument("--intervention", action="append", metavar="CODE",
                        help=f"add scenario C with this catalog item, e.g. C1a (repeat for pairs; see {CATALOG_FILE})")
    args = parser.parse_args(argv)

    run_dir, results, comparison, demand, timings, comparison_c = run_region(
        args.region, args.out, refetch=args.refetch, trips_per_home_hour=args.trips_per_home_hour,
        intervention_codes=args.intervention,
    )
    print_report(run_dir, results, comparison, title="Region run",
                 data_level=f"{DATA_LEVEL} (real map, assumed demand, not measured traffic)")
    if comparison_c:
        print_changes("C vs B", comparison_c)
        for row in results["C"].patch.table:
            print(f"  {row['intervention']}: {row['osm']} -> {', '.join(row['sumo_edges'])}: {row['change']}")
        if any(not i.changes_routes for i in results["C"].scenario.interventions):
            print("  Note: routes are fixed before the run, so items that only change delays "
                  "may understate how many drivers would avoid them.")
    homes = demand["homes"]
    print(f"\nDemand: {demand['trips']} trips from {homes['simulated']} of "
          f"{homes['total_in_extract']} estimated homes (the rest are accounted for in demand.json)")
    print("Timings: " + ", ".join(f"{k} {v} s" for k, v in timings.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
