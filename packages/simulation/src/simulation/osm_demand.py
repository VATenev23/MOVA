"""Assumed morning demand from OpenStreetMap: homes -> city centre (PLAN.md, "Traffic data").

This is an assumption, not a measurement (data level "working model"):

- Homes per building = footprint x floors / 70 m2. Floors come from the OSM
  tag when present; otherwise apartments get the median of tagged apartment
  blocks, houses 2, untagged buildings of 40-300 m2 get 2, larger ones 4.
  Untagged buildings under 40 m2 (garages, sheds) are ignored.
- Every home sends its trips toward the centre by the fastest route through
  the OSM extract, then in a straight line at 40 km/h from where it leaves.
- Speeds come from `maxspeed`, else from the road class.

Only the part of each route inside the study area matters for the simulation.
`study_area_flows` turns the routes into flows between points where trips
start inside the area or cross its boundary.
"""

from __future__ import annotations

import heapq
import math
import statistics
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass

# km/h by OSM road class when `maxspeed` is missing.
ROAD_SPEED_KMH = {
    "motorway": 90, "trunk": 60, "primary": 50, "secondary": 50, "tertiary": 40,
    "unclassified": 30, "residential": 30, "living_street": 10,
}
DRIVABLE = set(ROAD_SPEED_KMH) | {f"{k}_link" for k in ROAD_SPEED_KMH}
OFF_NETWORK_SPEED_MS = 40 / 3.6
M2_PER_HOME = 70
HOUSE_TYPES = {"residential", "house", "detached", "semidetached_house", "terrace"}


@dataclass(frozen=True)
class BBox:
    south: float
    west: float
    north: float
    east: float

    def contains(self, lat: float, lon: float) -> bool:
        return self.south <= lat <= self.north and self.west <= lon <= self.east


@dataclass(frozen=True)
class Building:
    lat: float
    lon: float
    homes: float


@dataclass(frozen=True)
class Flow:
    """Homes whose route to the centre uses the study area.

    The route starts at a building inside the area (`origin_point`, lat/lon),
    or enters the area at boundary node `origin_node`. It leaves at boundary
    node `destination_node`. Boundary nodes are OSM node ids at the dead ends
    of the clipped SUMO network, so they map to SUMO junctions exactly.
    """

    origin_point: tuple[float, float] | None
    origin_node: str | None
    destination_node: str
    homes: float


class RoadGraph:
    """Directed OSM road graph with free-flow travel times in seconds."""

    def __init__(self, nodes: dict[str, tuple[float, float]]):
        self.nodes = nodes
        self.out: dict[str, dict[str, float]] = defaultdict(dict)

    def add(self, a: str, b: str, seconds: float) -> None:
        self.out[a][b] = seconds

    def routes_to(self, target: tuple[float, float], exits: list[str]) -> dict[str, str]:
        """Next node on the fastest route to `target`, for every node that has one.

        Routes leave the graph at one of `exits`, then go straight to the
        target at OFF_NETWORK_SPEED_MS. Dijkstra on the reversed graph.
        """
        incoming: dict[str, dict[str, float]] = defaultdict(dict)
        for a, nbrs in self.out.items():
            for b, secs in nbrs.items():
                incoming[b][a] = secs
        best = {n: distance_m(self.nodes[n], target) / OFF_NETWORK_SPEED_MS for n in exits}
        queue = [(cost, n) for n, cost in best.items()]
        heapq.heapify(queue)
        next_hop: dict[str, str] = {}
        while queue:
            cost, b = heapq.heappop(queue)
            if cost > best[b]:
                continue
            for a, secs in incoming[b].items():
                if cost + secs < best.get(a, math.inf):
                    best[a] = cost + secs
                    next_hop[a] = b
                    heapq.heappush(queue, (best[a], a))
        self.reachable = set(best)
        return next_hop


def read_osm(path) -> tuple[RoadGraph, list[Building], BBox]:
    """Drivable roads and residential buildings from an OSM XML extract."""
    root = ET.parse(path).getroot()
    b = root.find("bounds").attrib
    extract = BBox(float(b["minlat"]), float(b["minlon"]), float(b["maxlat"]), float(b["maxlon"]))
    nodes = {
        n.attrib["id"]: (float(n.attrib["lat"]), float(n.attrib["lon"]))
        for n in root.iter("node")
    }
    graph = RoadGraph(nodes)
    building_ways = []
    for way in root.iter("way"):
        tags = {t.attrib["k"]: t.attrib["v"] for t in way.iter("tag")}
        refs = [nd.attrib["ref"] for nd in way.iter("nd") if nd.attrib["ref"] in nodes]
        if _is_drivable(tags):
            _add_road(graph, tags, refs)
        elif "building" in tags and len(refs) >= 3:
            building_ways.append((tags, refs))
    return graph, _estimate_homes(building_ways, nodes), extract


def _is_drivable(tags: dict[str, str]) -> bool:
    return (
        tags.get("highway") in DRIVABLE
        and tags.get("area") != "yes"
        and tags.get("access") not in ("no", "private")
    )


def _add_road(graph: RoadGraph, tags: dict[str, str], refs: list[str]) -> None:
    try:
        speed = float(tags["maxspeed"]) / 3.6
    except (KeyError, ValueError):
        speed = ROAD_SPEED_KMH[tags["highway"].removesuffix("_link")] / 3.6
    oneway = tags.get("oneway") or ("yes" if tags.get("junction") == "roundabout" else "no")
    for a, b in zip(refs, refs[1:]):
        secs = distance_m(graph.nodes[a], graph.nodes[b]) / speed
        if oneway == "-1":
            graph.add(b, a, secs)
            continue
        graph.add(a, b, secs)
        if oneway not in ("yes", "true", "1"):
            graph.add(b, a, secs)


def _estimate_homes(building_ways, nodes) -> list[Building]:
    apartment_levels = [
        float(t["building:levels"]) for t, _ in building_ways
        if t["building"] == "apartments" and _is_number(t.get("building:levels", ""))
    ]
    default_apartment_levels = statistics.median(apartment_levels) if apartment_levels else 6
    buildings = []
    for tags, refs in building_ways:
        points = [nodes[r] for r in refs]
        area = footprint_m2(points)
        kind = tags["building"]
        tagged = tags.get("building:levels", "")
        levels = float(tagged) if _is_number(tagged) else None
        if kind == "apartments":
            levels = levels or default_apartment_levels
        elif kind in HOUSE_TYPES:
            levels = levels or 2
        elif kind == "yes" and area >= 40:
            levels = levels or (2 if area <= 300 else 4)
        else:
            continue
        lat = sum(p[0] for p in points) / len(points)
        lon = sum(p[1] for p in points) / len(points)
        buildings.append(Building(lat, lon, area * levels / M2_PER_HOME))
    return buildings


@dataclass
class FlowSummary:
    flows: list[Flow]
    homes_total: float  # every estimated home in the extract
    homes_outside_routes: float  # their route to the centre never uses the study area
    homes_unrouted: float  # no route to the centre inside the extract


def study_area_flows(
    graph: RoadGraph,
    buildings: list[Building],
    extract: BBox,
    study: BBox,
    boundary_nodes: set[str],
    centre: tuple[float, float],
) -> FlowSummary:
    """Route every building's homes to the centre and keep the study-area part.

    A building inside `study` starts there and leaves at the first boundary
    node on its route. A building outside enters at a boundary node and leaves
    at the next one, if the route goes through the study area in between (a
    route can pass a boundary node while it runs along the outside). Only the
    first pass through the area is used. Every home is accounted for in the
    summary, including the ones that don't use the area.
    """
    exits = [n for n in graph.nodes if n in graph.out and _near_boundary(graph.nodes[n], extract)]
    next_hop = graph.routes_to(centre, exits)
    road_nodes = sorted(graph.reachable)
    flows: dict[tuple, float] = defaultdict(float)
    outside = unrouted = 0.0
    for building in buildings:
        start = _nearest(graph, road_nodes, (building.lat, building.lon))
        path = _follow(next_hop, start)
        crossings = [i for i, n in enumerate(path) if n in boundary_nodes]
        if study.contains(building.lat, building.lon):
            if not crossings:
                unrouted += building.homes
                continue
            point = (round(building.lat, 6), round(building.lon, 6))
            flows[(point, None, path[crossings[0]])] += building.homes
            continue
        through = next(
            ((i, j) for i, j in zip(crossings, crossings[1:])
             if any(study.contains(*graph.nodes[n]) for n in path[i + 1:j])),
            None,
        )
        if through is None:
            outside += building.homes
        else:
            flows[(None, path[through[0]], path[through[1]])] += building.homes
    return FlowSummary(
        flows=[Flow(p, o, d, homes) for (p, o, d), homes in flows.items()],
        homes_total=sum(b.homes for b in buildings),
        homes_outside_routes=outside,
        homes_unrouted=unrouted,
    )


def _follow(next_hop: dict[str, str], start: str) -> list[str]:
    path, node = [start], start
    while node in next_hop:
        node = next_hop[node]
        path.append(node)
    return path


def _nearest(graph: RoadGraph, candidates: list[str], point: tuple[float, float]) -> str:
    return min(candidates, key=lambda n: distance_m(graph.nodes[n], point))


def _near_boundary(point: tuple[float, float], box: BBox, margin_m: float = 60) -> bool:
    lat, lon = point
    to_lat_side = min(lat - box.south, box.north - lat) * 111_000
    to_lon_side = min(lon - box.west, box.east - lon) * 111_000 * math.cos(math.radians(lat))
    return min(to_lat_side, to_lon_side) < margin_m


def distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Equirectangular distance; accurate to well under 1% over a few km."""
    mean_lat = math.radians((a[0] + b[0]) / 2)
    dx = math.radians(b[1] - a[1]) * math.cos(mean_lat)
    dy = math.radians(b[0] - a[0])
    return math.hypot(dx, dy) * 6_371_000


def footprint_m2(points: list[tuple[float, float]]) -> float:
    origin = points[0]
    xy = [
        (math.radians(lon - origin[1]) * math.cos(math.radians(origin[0])) * 6_371_000,
         math.radians(lat - origin[0]) * 6_371_000)
        for lat, lon in points
    ]
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:]))) / 2


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False
