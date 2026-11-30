"""Bus lines in a scenario (decision 0005, plan §4.2).

A region's transit.json lists bus lines through the study area: where each
line enters and leaves, its stops, and its timetable. For one scenario this
module:

1. finds every stop's bus lane and each line's entry and exit edges once, on
   the network without the scenario's changes, so a closure can never move a
   stop or a line end to another street;
2. plans each line stop to stop in the scenario's network. A stop the network can no
   longer reach is left out of that line's buses and reported as missed,
   never silently dropped;
3. writes the buses as trips with stops, the same buses at the same times in
   A, B and C;
4. after SUMO, accounts for every bus (arrived / running / not departed /
   unroutable / missing, as for cars) and builds the contract's `transit` block.

Buses are a switch: when a scenario has no transit file, nothing here runs and
the car results are exactly what they were before buses existed.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

import sumolib

from .accounting import classify, summarize
from .outputs import ExpectedTrip, TripRecord

STOPS_FILE = "busstops.add.xml"
TRIPS_FILE = "buses.trips.xml"
BUS_TYPE = "bus"
CAR_VTYPE = "DEFAULT_VEHTYPE"  # the car trips name no type, so SUMO gives them this one
BUS_ID_PREFIX = "bus_"
GROUP_PREFIX = "bus:"
STOP_LENGTH_M = 15.0  # a SUMO busStop long enough for one 12 m bus
STOP_SEARCH_M = 30.0  # a platform further than this from any bus lane can't be placed
ENTRY_SEARCH_M = 40.0
HEADING_TOLERANCE_DEG = 70.0
# Assumed bus (plan §4.2, in the README): a 12 m city bus, slower to accelerate than a car.
BUS_VTYPE = '<vType id="bus" vClass="bus" length="12" accel="1.2" decel="4.0" maxSpeed="13.89" guiShape="bus"/>'

# "HH:MM" or "HH:MM:SS" (GTFS gives seconds). Times of 24:00 and later are not clock times here.
_CLOCK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")
_MODEL_ZERO = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")  # HH:MM only, as the contract's pattern


class TransitError(ValueError):
    """transit.json is malformed. The run stops instead of guessing."""


@dataclass(frozen=True)
class Point:
    lat: float
    lon: float
    heading_deg: float  # direction of travel, clockwise from north


@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Line:
    id: str  # line and direction, e.g. "9:centre"
    line: str
    direction: str
    enter: Point
    leave: Point
    stops: tuple[Stop, ...]
    enter_offset_s: float  # terminal departure -> entering the study area
    departures: tuple[str, ...]  # clock times, "HH:MM" or "HH:MM:SS" (at the terminal, or at the first stop in the area for GTFS)

    @property
    def group(self) -> str:
        return GROUP_PREFIX + self.id


@dataclass(frozen=True)
class Bus:
    id: str
    line: Line
    depart_s: float  # model seconds, when the bus enters the study area


@dataclass(frozen=True)
class Transit:
    source: dict
    clock_at_model_zero: str
    dwell_s: float
    lines: tuple[Line, ...]

    def buses(self, end_s: float) -> list[Bus]:
        """Every timetabled bus that enters the study area inside [0, end_s)."""
        zero = _seconds(self.clock_at_model_zero)
        out = []
        for index, line in enumerate(self.lines):
            times = sorted(_seconds(d) + line.enter_offset_s - zero for d in line.departures)
            inside = [t for t in times if 0 <= t < end_s]
            out += [Bus(f"{BUS_ID_PREFIX}{index}_{n}", line, t) for n, t in enumerate(inside)]
        return sorted(out, key=lambda b: (b.depart_s, b.id))


def load(path: Path) -> Transit:
    """Read and check transit.json. Anything missing or malformed is an error, not a default."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        source = raw["source"]
        for key in ("kind", "label", "attribution"):
            if not isinstance(source.get(key), str) or not source[key]:
                raise TransitError(f"source.{key} is missing")
        if source["kind"] not in ("timetable", "gtfs"):
            raise TransitError(f"source.kind must be timetable or gtfs, not {source['kind']!r}")
        clock = raw["clock_at_model_zero"]
        if not _MODEL_ZERO.match(clock):
            raise TransitError(f"clock_at_model_zero must be HH:MM, not {clock!r}")
        dwell = float(raw["dwell_s"])
        if dwell < 0:
            raise TransitError("dwell_s can't be negative")
        lines = tuple(_line(item) for item in raw["lines"])
    except KeyError as missing:
        raise TransitError(f"{path}: {missing.args[0]} is missing") from None
    except (TypeError, ValueError, AttributeError) as error:
        if isinstance(error, TransitError):
            raise
        raise TransitError(f"{path}: {error}") from None
    ids = [line.id for line in lines]
    if len(ids) != len(set(ids)):
        raise TransitError(f"line ids repeat: {ids}")
    for line in lines:
        stop_ids = [s.id for s in line.stops]
        if len(stop_ids) != len(set(stop_ids)):
            raise TransitError(f"line {line.id}: stop ids repeat")
    return Transit(source=source, clock_at_model_zero=clock, dwell_s=dwell, lines=lines)


def _line(item: dict) -> Line:
    departures = tuple(item["departures"])
    for d in departures:
        if not _CLOCK.match(d):
            raise TransitError(f"line {item['id']}: departure {d!r} isn't HH:MM or HH:MM:SS")
    if not item["stops"]:
        raise TransitError(f"line {item['id']} has no stops")
    return Line(
        id=item["id"],
        line=item["line"],
        direction=item["direction"],
        enter=Point(float(item["enter"]["lat"]), float(item["enter"]["lon"]), float(item["enter"]["heading_deg"])),
        leave=Point(float(item["leave"]["lat"]), float(item["leave"]["lon"]), float(item["leave"]["heading_deg"])),
        stops=tuple(Stop(s["id"], s["name"], float(s["lat"]), float(s["lon"])) for s in item["stops"]),
        enter_offset_s=_offset(item),
        departures=departures,
    )


def _offset(item: dict) -> float:
    offset = float(item["enter_offset_s"])
    if offset < 0:
        raise TransitError(f"line {item['id']}: enter_offset_s can't be negative")
    return offset


def _seconds(clock: str) -> int:
    hours, minutes, *rest = map(int, clock.split(":"))
    return hours * 3600 + minutes * 60 + (rest[0] if rest else 0)


# --- placing stops and planning routes ------------------------------------------------


@dataclass(frozen=True)
class Placement:
    stop_id: str
    sumo_id: str  # ASCII id for SUMO files
    lane_id: str
    edge_id: str
    start: float
    end: float


@dataclass(frozen=True)
class Resolved:
    """Where the stops and line ends are on the network without the scenario's changes."""

    placements: dict[str, Placement]  # stop id -> lane (stops that can't be placed even there are absent)
    enter: dict[str, str | None]  # line id -> entry edge id
    leave: dict[str, str | None]


def resolve(base_net: sumolib.net.Net, transit: Transit) -> Resolved:
    """Find stops and line ends once, on the unchanged network. A scenario only checks these ids still exist."""
    ends = {line.id: (edge_at(base_net, line.enter), edge_at(base_net, line.leave)) for line in transit.lines}
    return Resolved(
        placements=place_stops(base_net, transit),
        enter={lid: e.getID() if e else None for lid, (e, _) in ends.items()},
        leave={lid: e.getID() if e else None for lid, (_, e) in ends.items()},
    )


def _edge(net: sumolib.net.Net, edge_id: str | None):
    return net.getEdge(edge_id) if edge_id is not None and net.hasEdge(edge_id) else None


def _lane_exists(net: sumolib.net.Net, placement: Placement) -> bool:
    edge = _edge(net, placement.edge_id)
    return edge is not None and any(lane.getID() == placement.lane_id for lane in edge.getLanes())


@dataclass
class LinePlan:
    line: Line
    enter_edge: str | None
    leave_edge: str | None
    served: list[str]  # stop ids the buses stop at, in order
    missed: list[str]  # stop ids the network can't reach (or can't place)
    edges: list[str]  # the planned route; empty when the line can't run at all

    @property
    def runs(self) -> bool:
        return bool(self.edges)

    @property
    def length_m(self) -> float | None:
        return None if not self.edges else self._length

    _length: float = 0.0


def place_stops(net: sumolib.net.Net, transit: Transit) -> dict[str, Placement]:
    """Put each stop on the nearest bus lane (within 30 m) that has the platform on its right.

    Stops that can't be placed are left out; plan_line reports them as missed.
    """
    placements = {}
    for line in transit.lines:
        for stop in line.stops:
            if stop.id in placements:
                continue
            placed = _place(net, stop, f"busstop_{len(placements)}")
            if placed is not None:
                placements[stop.id] = placed
    return placements


def _place(net: sumolib.net.Net, stop: Stop, sumo_id: str) -> Placement | None:
    x, y = net.convertLonLat2XY(stop.lon, stop.lat)
    # Only a lane with the platform on its right: a bus on the other side of the
    # street can't use the stop, so if that lane is gone the stop is missed.
    candidates = [
        (dist, lane.getID(), lane)
        for lane, dist in net.getNeighboringLanes(x, y, STOP_SEARCH_M)
        if lane.allows("bus") and _platform_on_right(lane.getShape(), (x, y))
    ]
    if not candidates:
        return None
    _, _, lane = min(candidates)
    pos, _ = lane.getClosestLanePosAndDist((x, y))
    length = lane.getLength()
    half = min(STOP_LENGTH_M, length) / 2
    start = min(max(pos - half, 0.0), length - 2 * half)
    return Placement(stop.id, sumo_id, lane.getID(), lane.getEdge().getID(), round(start, 2), round(start + 2 * half, 2))


def _platform_on_right(shape: list[tuple[float, float]], point: tuple[float, float]) -> bool:
    """True when the point is on the right of the lane's direction of travel (traffic drives on the right)."""
    px, py = point
    best, side = math.inf, 0.0
    for (ax, ay), (bx, by) in zip(shape, shape[1:]):
        dx, dy = bx - ax, by - ay
        seg = dx * dx + dy * dy
        t = 0.0 if seg == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg))
        cx, cy = ax + t * dx, ay + t * dy
        d = (px - cx) ** 2 + (py - cy) ** 2
        if d < best:
            best, side = d, dx * (py - ay) - dy * (px - ax)
    return side < 0


def edge_at(net: sumolib.net.Net, point: Point) -> sumolib.net.edge.Edge | None:
    """The nearest bus edge near the point whose direction matches the line's."""
    x, y = net.convertLonLat2XY(point.lon, point.lat)
    for edge, _ in sorted(net.getNeighboringEdges(x, y, ENTRY_SEARCH_M), key=lambda t: (t[1], t[0].getID())):
        if edge.allows("bus") and _heading_diff(_bearing(edge), point.heading_deg) < HEADING_TOLERANCE_DEG:
            return edge
    return None


def _bearing(edge) -> float:
    (x1, y1), (x2, y2) = edge.getShape()[0], edge.getShape()[-1]
    return math.degrees(math.atan2(x2 - x1, y2 - y1)) % 360


def _heading_diff(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def plan_line(net: sumolib.net.Net, line: Line, resolved: Resolved) -> LinePlan:
    """Route the line stop to stop through this network, as fast as a free road allows (like duarouter).

    Only the edges and lanes `resolve` found count: if this network has lost one,
    the stop is missed (or, for a line end, the line can't run). Nothing is moved.
    """
    enter, leave = _edge(net, resolved.enter[line.id]), _edge(net, resolved.leave[line.id])
    plan = LinePlan(line, enter.getID() if enter else None, leave.getID() if leave else None, [], [], [])
    if enter is None or leave is None:
        plan.missed = [s.id for s in line.stops]
        return plan
    edges, here = [enter], enter
    for stop in line.stops:
        placed = resolved.placements.get(stop.id)
        target = net.getEdge(placed.edge_id) if placed and _lane_exists(net, placed) else None
        path = _path(net, here, target) if target is not None else None
        if path is None:
            plan.missed.append(stop.id)
            continue
        edges += path[1:]
        here = target
        plan.served.append(stop.id)
    tail = _path(net, here, leave)
    if tail is None:
        # The bus can't get out of the area: it has no route at all (unroutable, like a car).
        plan.missed = [s.id for s in line.stops]
        plan.served = []
        return plan
    edges += tail[1:]
    plan.edges = [e.getID() for e in edges]
    plan._length = sum(e.getLength() for e in edges)
    return plan


def _path(net: sumolib.net.Net, start, end):
    if start == end:
        return [start]
    path, _ = net.getFastestPath(start, end, vClass="bus")
    return path


# --- writing the SUMO inputs ----------------------------------------------------------


def write_inputs(net: sumolib.net.Net, transit: Transit, resolved: Resolved, end_s: float, out_dir: Path):
    """Write busstops.add.xml and buses.trips.xml for this scenario's network.

    Returns (plans by line id, the buses, their expected trips).
    """
    # A stop whose lane this network no longer has can't be written: SUMO would refuse it.
    placements = {k: p for k, p in resolved.placements.items() if _lane_exists(net, p)}
    plans = {line.id: plan_line(net, line, resolved) for line in transit.lines}
    buses = transit.buses(end_s)

    stops = "".join(
        f'  <busStop id="{p.sumo_id}" lane={quoteattr(p.lane_id)} startPos="{p.start}" endPos="{p.end}"/>\n'
        for p in placements.values()
    )
    (out_dir / STOPS_FILE).write_text(f"<additional>\n{stops}</additional>\n", encoding="utf-8")

    trips = []
    for bus in buses:
        plan = plans[bus.line.id]
        if not plan.runs:
            continue  # never routed: classify() counts these buses as unroutable
        stop_xml = "".join(
            f'    <stop busStop="{placements[s].sumo_id}" duration="{transit.dwell_s:g}"/>\n' for s in plan.served
        )
        trips.append(
            f'  <trip id="{bus.id}" type="{BUS_TYPE}" depart="{bus.depart_s:.2f}" '
            f'from={quoteattr(plan.enter_edge)} to={quoteattr(plan.leave_edge)} departLane="best">\n'
            f'    <param key="group" value={quoteattr(bus.line.group)}/>\n{stop_xml}  </trip>\n'
        )
    (out_dir / TRIPS_FILE).write_text(f"<routes>\n  {BUS_VTYPE}\n{''.join(trips)}</routes>\n", encoding="utf-8")

    expected = [ExpectedTrip(b.id, b.line.group, b.depart_s) for b in buses]
    return plans, buses, expected


# --- results --------------------------------------------------------------------------


def results(
    transit: Transit,
    plans: dict[str, LinePlan],
    base_plans: dict[str, LinePlan],
    expected: list[ExpectedTrip],
    routed_ids: set[str],
    records: list[TripRecord],
    end_s: float,
    net: sumolib.net.Net,
) -> dict:
    """The contract's `transit` block for one scenario (packages/contracts, "Buses")."""
    bus_ids = {t.id for t in expected}
    outcomes, _ = classify(expected, routed_ids, [r for r in records if r.id in bus_ids], end_s)
    metrics = summarize(outcomes)
    lines = []
    for line in transit.lines:
        plan, base = plans[line.id], base_plans[line.id]
        m = metrics.get(line.group)
        counts = {k: getattr(m, k) if m else 0 for k in ("expected", "arrived", "running", "not_departed", "unroutable", "missing")}
        # Scenario route minus the unchanged one. A missed stop shortens the route, so this
        # can be negative: it is read together with missed_stops, never alone.
        detour = 0.0
        if plan.runs and base.runs:
            detour = round(plan.length_m - base.length_m, 1)
        lines.append({
            "id": line.id,
            "line": line.line,
            "direction": line.direction,
            "buses": counts,
            "mean_time_s": _round(m.mean_time) if m else None,
            "p90_time_s": _round(m.p90_time) if m else None,
            "stops": [{"id": s.id, "name": s.name, "served": s.id in plan.served} for s in line.stops],
            "missed_stops": len(plan.missed),
            "detour_m": detour,
            "geometry": {"type": "LineString", "coordinates": _geometry(net, plan)},
        })
    return {
        "source": {
            "kind": transit.source["kind"],
            "label": transit.source["label"],
            "attribution": transit.source["attribution"],
            "clock_at_model_zero": transit.clock_at_model_zero,
            "dwell_s": transit.dwell_s,
        },
        "lines": lines,
        "stops_geojson": _stops_geojson(transit),
    }


def quality_codes(block: dict | None) -> list[dict]:
    """Bus reasons a scenario must not be recommended, as contract codes."""
    if not block:
        return []
    missed = sum(line["missed_stops"] for line in block["lines"])
    incomplete = sum(line["buses"]["expected"] - line["buses"]["arrived"] for line in block["lines"])
    counts = {"bus_missed_stop": missed, "bus_incomplete": incomplete}
    return [{"code": code, "count": n} for code, n in counts.items() if n]


QUALITY_MESSAGES = {
    "bus_missed_stop": "{} bus stops can't be reached",
    "bus_incomplete": "{} buses did not arrive",
}


def quality_reasons(block: dict | None) -> list[str]:
    return [QUALITY_MESSAGES[r["code"]].format(r["count"]) for r in quality_codes(block)]


def compare(base: dict, variant: dict) -> dict:
    """Variant minus base per line (contract `comparisons[i].transit`). A time change is null if either side is."""
    old = {line["id"]: line for line in base["lines"]}
    out = {}
    for line in variant["lines"]:
        b = old[line["id"]]
        out[line["id"]] = {
            "mean_time_change_s": _diff(line["mean_time_s"], b["mean_time_s"]),
            "p90_time_change_s": _diff(line["p90_time_s"], b["p90_time_s"]),
            "missed_stops_change": line["missed_stops"] - b["missed_stops"],
            "detour_change_m": round(line["detour_m"] - b["detour_m"], 1),
            "same_buses_completed": b["buses"]["arrived"] == line["buses"]["arrived"] == b["buses"]["expected"],
        }
    return out


def _diff(new, old):
    return None if new is None or old is None else round(new - old, 2)


def _round(value):
    return None if value is None else round(value, 2)


def _geometry(net: sumolib.net.Net, plan: LinePlan) -> list[list[float]]:
    """The planned route in WGS84; for a line that can't run, its enter, stops and leave points."""
    if plan.edges:
        points = [p for e in plan.edges for p in net.getEdge(e).getShape()]
        coords = [[round(c, 7) for c in net.convertXY2LonLat(x, y)] for x, y in points]
    else:
        line = plan.line
        coords = [[line.enter.lon, line.enter.lat], *[[s.lon, s.lat] for s in line.stops], [line.leave.lon, line.leave.lat]]
    deduped = [c for i, c in enumerate(coords) if i == 0 or c != coords[i - 1]]
    return deduped if len(deduped) >= 2 else deduped * 2


def _stops_geojson(transit: Transit) -> dict:
    lines_at: dict[str, list[str]] = {}
    stops: dict[str, Stop] = {}
    for line in transit.lines:
        for stop in line.stops:
            stops.setdefault(stop.id, stop)
            lines_at.setdefault(stop.id, []).append(line.id)
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [s.lon, s.lat]},
         "properties": {"id": s.id, "name": s.name, "lines": lines_at[s.id]}}
        for s in stops.values()
    ]}
