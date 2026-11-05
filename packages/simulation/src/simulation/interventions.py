"""Catalog interventions applied to a network (D2: docs/decisions/0002-intervention-catalog.md).

A region's catalog (data/regions/<id>/interventions.json) names OSM nodes and
ways. For each scenario that uses interventions, pipeline.run_scenario:

1. builds the network with the closure (as for B) and calls `resolve`, which
   turns the catalog items into plain XML patches for that network and writes
   the explicit table of what changes where (brief §7);
2. lets netconvert apply the patches. Generated .net.xml is never edited;
3. calls `check_network`, which reads the patched network back and fails if
   any change is missing or something else changed (e.g. a lost edge);
4. writes the traffic-light programs as a SUMO additional file. The link
   indices of a new light exist only after netconvert, so this comes last;
5. after the run, calls `check_lights`, which reads SUMO's switch log to
   confirm each light really ran our program with our green times.

Kinds of intervention (catalog `kind`):
- traffic_light: a junction becomes a fixed-time light; a share of the green
  goes to one street (`favoured_way`).
- priority: the edges along a path of OSM nodes get a higher priority, so
  netconvert gives that route right of way at the junctions inside the path.
- speed: a speed limit on whole OSM ways or on parts between OSM nodes.
- turn_ban: the connections from one OSM way into another at a junction are
  deleted.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import sumolib

from .netlookup import edge_between, edges_of_way, is_edge_of_way, junction

CATALOG_FILE = "interventions.json"
NODE_PATCH = "interventions.nod.xml"
EDGE_PATCH = "interventions.edg.xml"
CONNECTION_PATCH = "interventions.con.xml"
LIGHTS_FILE = "interventions.add.xml"
TABLE_FILE = "interventions.json"
KINDS = ("traffic_light", "priority", "speed", "turn_ban")


class InterventionError(ValueError):
    """A catalog item can't be applied, or wasn't applied as planned. The run stops."""


@dataclass(frozen=True)
class Intervention:
    """One catalog item with one chosen variant, e.g. C1 variant "a" = C1a."""

    id: str
    variant: str | None
    label: str  # Bulgarian, copied from the catalog so a report reads on its own
    changes_routes: bool  # False: only delays change, routing is fixed before the run
    kind: str
    params: dict  # kind-specific values, the variant's values merged in

    @property
    def code(self) -> str:
        return self.id + (self.variant or "")


@dataclass(frozen=True)
class Catalog:
    items: dict[str, Intervention]  # by code: "C1a", "C2", ...
    excluded_pairs: list[dict]  # {"items": ["C2", "C3"], "reason": "..."}

    def pick(self, codes: list[str]) -> tuple[Intervention, ...]:
        """The interventions for one scenario. Refuses unknown codes and excluded combinations."""
        unknown = [c for c in codes if c not in self.items]
        if unknown:
            raise InterventionError(f"not in the catalog: {', '.join(unknown)} (known: {', '.join(self.items)})")
        picked = tuple(self.items[c] for c in codes)
        ids = [i.id for i in picked]
        for item_id in set(ids):
            if ids.count(item_id) > 1:
                raise InterventionError(f"{item_id} is picked twice: one variant per intervention")
        for pair in self.excluded_pairs:
            if set(pair["items"]) <= set(ids):
                raise InterventionError(f"{' + '.join(pair['items'])} are not combined: {pair['reason']}")
        return picked


def load_catalog(path: Path) -> Catalog:
    data = json.loads(path.read_text(encoding="utf-8"))
    items: dict[str, Intervention] = {}
    for item in data["items"]:
        if item["kind"] not in KINDS:
            raise InterventionError(f"{item['id']}: unknown kind {item['kind']!r}")
        common = {k: v for k, v in item.items()
                  if k not in ("id", "label", "changes_routes", "kind", "variants", "where", "why")}
        for variant, extra in (item.get("variants") or {None: {}}).items():
            extra = dict(extra)
            label = extra.pop("label", item["label"])
            intervention = Intervention(
                id=item["id"], variant=variant, label=label,
                changes_routes=item["changes_routes"], kind=item["kind"], params={**common, **extra},
            )
            items[intervention.code] = intervention
    return Catalog(items=items, excluded_pairs=data.get("excluded_pairs", []))


@dataclass(frozen=True)
class LightPlan:
    """A new traffic light, timed after netconvert has built it."""

    code: str
    node: str  # SUMO junction id = traffic light id
    favoured_edges: tuple[str, ...]
    cycle_s: int
    favoured_green_share: float


@dataclass
class Patch:
    """Plain XML changes for one scenario plus the explicit table of what changed (brief §7)."""

    interventions: tuple[Intervention, ...]
    nodes: dict[str, dict] = field(default_factory=dict)  # junction id -> attributes
    edges: dict[str, dict] = field(default_factory=dict)  # edge id -> attributes
    deleted_connections: list[tuple[str, str]] = field(default_factory=list)
    lights: list[LightPlan] = field(default_factory=list)
    major_moves: list[tuple[str, str, str]] = field(default_factory=list)  # (code, from edge, to edge)
    table: list[dict] = field(default_factory=list)
    timings: dict[str, list[dict]] = field(default_factory=dict)  # light code -> planned phases

    def set_edge(self, code: str, edge: str, attribute: str, value: str) -> None:
        current = self.edges.setdefault(edge, {}).get(attribute)
        if current is not None and current != value:
            raise InterventionError(f"{code}: edge {edge} {attribute} is already set to {current} by another item")
        self.edges[edge][attribute] = value

    def netconvert_args(self, out_dir: Path) -> list[str]:
        """Write the patch files into out_dir and return the netconvert options that load them."""
        args = []
        if self.nodes:
            root = ET.Element("nodes")
            for node_id, attrs in self.nodes.items():
                ET.SubElement(root, "node", {"id": node_id, **attrs})
            _write_xml(root, out_dir / NODE_PATCH)
            args += ["--node-files", NODE_PATCH]
        if self.edges:
            root = ET.Element("edges")
            for edge_id, attrs in self.edges.items():
                ET.SubElement(root, "edge", {"id": edge_id, **attrs})
            _write_xml(root, out_dir / EDGE_PATCH)
            args += ["--edge-files", EDGE_PATCH]
        if self.deleted_connections:
            root = ET.Element("connections")
            for from_edge, to_edge in self.deleted_connections:
                ET.SubElement(root, "delete", {"from": from_edge, "to": to_edge})
            _write_xml(root, out_dir / CONNECTION_PATCH)
            args += ["--connection-files", CONNECTION_PATCH]
        return args

    def contract_items(self, net: sumolib.net.Net) -> list[dict]:
        """The `interventions` entries of a C scenario (packages/contracts, scenario C)."""
        items = []
        for intervention in self.interventions:
            rows = [r for r in self.table if r["intervention"] == intervention.code]
            edges = sorted({e for r in rows for e in r["sumo_edges"]})
            point = _point(net, intervention, rows)
            items.append({
                "id": intervention.id,
                "variant": intervention.variant,
                "label": intervention.label,
                "changes_routes": intervention.changes_routes,
                "edge_ids": edges,
                "point": point,
            })
        return items


def resolve(net: sumolib.net.Net, interventions: tuple[Intervention, ...]) -> Patch:
    """Turn catalog items into patches for `net`, the network with the closure already applied."""
    patch = Patch(interventions=interventions)
    for intervention in interventions:
        try:
            _RESOLVERS[intervention.kind](net, intervention, patch)
        except ValueError as error:
            raise InterventionError(f"{intervention.code}: {error}") from error
    banned = set(patch.deleted_connections)
    for code, from_edge, to_edge in patch.major_moves:
        if (from_edge, to_edge) in banned:
            ban = next(r["intervention"] for r in patch.table
                       if from_edge in r["sumo_edges"] and to_edge in r["sumo_edges"] and r["intervention"] != code)
            raise InterventionError(
                f"{code} + {ban} contradict each other: {ban} bans the turn {from_edge} -> {to_edge} "
                f"that {code} gives right of way"
            )
    return patch


def _resolve_traffic_light(net, intervention: Intervention, patch: Patch) -> None:
    p = intervention.params
    node = junction(net, p["node"])
    if node.getType().startswith("traffic_light"):
        raise InterventionError(f"junction {node.getID()} is already a traffic light")
    favoured = tuple(e.getID() for e in node.getIncoming() if is_edge_of_way(e.getID(), p["favoured_way"]))
    if not favoured:
        raise InterventionError(f"no edge of OSM way {p['favoured_way']} drives into junction {node.getID()}")
    share = float(p["favoured_green_share"])
    if not 0 < share < 1:
        raise InterventionError(f"favoured_green_share must be between 0 and 1, got {share}")
    patch.nodes[node.getID()] = {"type": "traffic_light"}
    patch.lights.append(LightPlan(intervention.code, node.getID(), favoured, int(p["cycle_s"]), share))
    patch.table.append({
        "intervention": intervention.code,
        "osm": f"node {p['node']}",
        "sumo_junction": node.getID(),
        "sumo_edges": list(favoured),
        "change": f"traffic light, fixed {p['cycle_s']} s cycle, {share:.0%} of the green "
                  f"for OSM way {p['favoured_way']}",
    })


def _resolve_priority(net, intervention: Intervention, patch: Patch) -> None:
    p = intervention.params
    path = p["path_osm_nodes"]
    if len(path) < 3:
        raise InterventionError("a priority path needs at least 3 OSM nodes (one junction inside)")
    edges = [edge_between(net, a, b) for a, b in zip(path, path[1:])]
    for edge in edges:
        patch.set_edge(intervention.code, edge, "priority", str(p["priority"]))
    patch.major_moves += [(intervention.code, a, b) for a, b in zip(edges, edges[1:])]
    patch.table.append({
        "intervention": intervention.code,
        "osm": "path of OSM nodes " + " -> ".join(path),
        "sumo_edges": edges,
        "change": f"priority {p['priority']}: right of way along the path",
    })


def _resolve_speed(net, intervention: Intervention, patch: Patch) -> None:
    p = intervention.params
    speed = f"{float(p['speed_m_s']):.2f}"
    for way in p["ways"]:
        edges = edges_of_way(net, way["osm_way"])
        if "between_osm_nodes" in way:
            inside = {junction(net, n).getID() for n in way["between_osm_nodes"]}
            edges = [e for e in edges
                     if {net.getEdge(e).getFromNode().getID(), net.getEdge(e).getToNode().getID()} <= inside]
            if not edges:
                raise InterventionError(f"no edge of OSM way {way['osm_way']} between {way['between_osm_nodes']}")
        for edge in edges:
            patch.set_edge(intervention.code, edge, "speed", speed)
        where = f" between OSM nodes {', '.join(way['between_osm_nodes'])}" if "between_osm_nodes" in way else ""
        patch.table.append({
            "intervention": intervention.code,
            "osm": f"way {way['osm_way']}{where}",
            "sumo_edges": edges,
            "change": f"speed {speed} m/s",
        })


def _resolve_turn_ban(net, intervention: Intervention, patch: Patch) -> None:
    p = intervention.params
    node = junction(net, p["node"])
    approaches = [e for e in node.getIncoming() if is_edge_of_way(e.getID(), p["from_osm_way"])]
    if "from_osm_node" in p:  # a way through the junction comes in from two sides
        side = junction(net, p["from_osm_node"]).getID()
        approaches = [e for e in approaches if e.getFromNode().getID() == side]
    if len(approaches) != 1:
        raise InterventionError(
            f"OSM way {p['from_osm_way']} comes into junction {node.getID()} on {len(approaches)} edges "
            f"({', '.join(e.getID() for e in approaches) or 'none'}); a turn ban needs exactly one, "
            "so name the side it comes from with from_osm_node"
        )
    banned = [
        (approaches[0].getID(), to.getID())
        for to in approaches[0].getOutgoing() if is_edge_of_way(to.getID(), p["to_osm_way"])
    ]
    if not banned:
        raise InterventionError(
            f"no turn from OSM way {p['from_osm_way']} into {p['to_osm_way']} at junction {node.getID()}"
        )
    patch.deleted_connections += banned
    patch.table.append({
        "intervention": intervention.code,
        "osm": f"node {p['node']}: way {p['from_osm_way']} -> way {p['to_osm_way']}",
        "sumo_junction": node.getID(),
        "sumo_edges": sorted({e for pair in banned for e in pair}),
        "change": "turn banned: " + ", ".join(f"{a} -> {b}" for a, b in banned),
    })


_RESOLVERS = {
    "traffic_light": _resolve_traffic_light,
    "priority": _resolve_priority,
    "speed": _resolve_speed,
    "turn_ban": _resolve_turn_ban,
}


def check_network(before: sumolib.net.Net, after: sumolib.net.Net, patch: Patch) -> None:
    """Fail unless every planned change is in `after` and nothing else was lost."""
    problems = []
    lost = {e.getID() for e in before.getEdges()} - {e.getID() for e in after.getEdges()}
    if lost:
        problems.append(f"edges disappeared: {sorted(lost)}")
    for node_id in patch.nodes:
        if not after.getNode(node_id).getType().startswith("traffic_light"):
            problems.append(f"junction {node_id} is not a traffic light")
    for edge_id, attrs in patch.edges.items():
        edge = after.getEdge(edge_id)
        if "speed" in attrs and any(abs(lane.getSpeed() - float(attrs["speed"])) > 0.01 for lane in edge.getLanes()):
            problems.append(f"edge {edge_id} speed is {edge.getSpeed()}, not {attrs['speed']}")
        if "priority" in attrs and edge.getPriority() != int(attrs["priority"]):
            problems.append(f"edge {edge_id} priority is {edge.getPriority()}, not {attrs['priority']}")
    for from_edge, to_edge in patch.deleted_connections:
        if after.getEdge(to_edge) in after.getEdge(from_edge).getOutgoing():
            problems.append(f"turn {from_edge} -> {to_edge} still exists")
    for code, from_edge, to_edge in patch.major_moves:
        connections = after.getEdge(from_edge).getOutgoing().get(after.getEdge(to_edge), [])
        if not connections:
            problems.append(f"{code}: no turn {from_edge} -> {to_edge}")
        elif any(c.getState() != "M" for c in connections):
            problems.append(f"{code}: {from_edge} -> {to_edge} still has to give way")
    if problems:
        raise InterventionError("the patched network is not as planned:\n- " + "\n- ".join(problems))


def write_lights(net: sumolib.net.Net, patch: Patch, out_dir: Path) -> list[str]:
    """Write the light programs (and their switch logs) as an additional file. Returns sumo options."""
    if not patch.lights:
        return []
    root = ET.Element("additional")
    for plan in patch.lights:
        tls = net.getTLS(plan.node)
        default = next(iter(tls.getPrograms().values()))
        favoured_links = {index for in_lane, _, index in tls.getConnections()
                          if in_lane.getEdge().getID() in plan.favoured_edges}
        states = [phase.state for phase in default.getPhases()]
        durations = split_green(
            states,
            [round(phase.duration) for phase in default.getPhases()],
            favoured_links,
            plan.cycle_s,
            plan.favoured_green_share,
        )
        logic = ET.SubElement(root, "tlLogic", {
            "id": tls.getID(), "programID": plan.code, "type": "static", "offset": "0",
        })
        for state, duration in zip(states, durations):
            ET.SubElement(logic, "phase", {"duration": str(duration), "state": state})
        ET.SubElement(root, "timedEvent", {
            "type": "SaveTLSSwitchTimes", "source": tls.getID(), "dest": _switch_log(plan),
        })
        patch.timings[plan.code] = [{"state": s, "duration_s": d} for s, d in zip(states, durations)]
        favoured_green = sum(d for s, d in zip(states, durations) if _green_for(s, favoured_links))
        for row in patch.table:
            if row["intervention"] == plan.code:
                row["program"] = {"id": plan.code, "cycle_s": sum(durations), "favoured_green_s": favoured_green,
                                  "phases": patch.timings[plan.code]}
    _write_xml(root, out_dir / LIGHTS_FILE)
    return [LIGHTS_FILE]


def split_green(
    states: list[str],
    durations: list[int],
    favoured_links: set[int],
    cycle_s: int,
    favoured_share: float,
) -> list[int]:
    """New phase durations in whole seconds.

    Yellow phases keep their length. The rest of the cycle is green time:
    `favoured_share` of it goes to the phases where a favoured link has green,
    the remainder to the other green phases, each group split in proportion
    to netconvert's default durations.
    """
    transition = [("y" in s) or not any(c in "Gg" for c in s) for s in states]
    favoured = [not t and _green_for(s, favoured_links) for s, t in zip(states, transition)]
    other = [not t and not f for t, f in zip(transition, favoured)]
    if not any(favoured) or not any(other):
        raise InterventionError("the light needs green phases both for the favoured street and for the others")
    green_s = cycle_s - sum(d for d, t in zip(durations, transition) if t)
    if green_s <= 0:
        raise InterventionError(f"a {cycle_s} s cycle leaves no green time after the yellow phases")
    favoured_s = round(green_s * favoured_share)
    result = list(durations)
    for group, total in ((favoured, favoured_s), (other, green_s - favoured_s)):
        indices = [i for i, in_group in enumerate(group) if in_group]
        weights = [durations[i] for i in indices]
        for i, seconds in zip(indices, _split_whole(total, weights)):
            if seconds < 1:
                raise InterventionError("a green phase would get less than 1 s")
            result[i] = seconds
    return result


def check_lights(patch: Patch, out_dir: Path) -> None:
    """Fail unless SUMO ran each planned program, with the planned green for the favoured street."""
    for plan in patch.lights:
        log = out_dir / _switch_log(plan)
        switches = ET.parse(log).getroot().findall("tlsSwitch") if log.exists() else []
        if not switches:
            raise InterventionError(f"{plan.code}: no switch log from light {plan.node}, can't confirm the program ran")
        programs = {s.get("programID") for s in switches}
        if programs != {plan.code}:
            raise InterventionError(f"{plan.code}: light {plan.node} ran program(s) {sorted(programs)}")
        planned = next(r["program"]["favoured_green_s"] for r in patch.table if r["intervention"] == plan.code)
        # A green cut short by the end of the simulation is shorter, never longer.
        greens = [float(s.get("duration")) for s in switches
                  if s.get("fromLane").rsplit("_", 1)[0] in plan.favoured_edges]
        if not greens:
            raise InterventionError(f"{plan.code}: the favoured street never got green")
        if max(greens) > planned + 0.01:
            raise InterventionError(f"{plan.code}: the favoured street got {max(greens)} s of green, planned {planned} s")


def _green_for(state: str, links: set[int]) -> bool:
    return any(state[i] in "Gg" for i in links)


def _split_whole(total: int, weights: list[int]) -> list[int]:
    """Split `total` seconds in proportion to `weights`, keeping the sum (largest remainder)."""
    exact = [total * w / sum(weights) for w in weights]
    whole = [int(x) for x in exact]
    for i in sorted(range(len(exact)), key=lambda i: exact[i] - whole[i], reverse=True)[: total - sum(whole)]:
        whole[i] += 1
    return whole


def _switch_log(plan: LightPlan) -> str:
    return f"tls-switches-{plan.code}.xml"


def _point(net: sumolib.net.Net, intervention: Intervention, rows: list[dict]) -> list[float]:
    """WGS84 [lon, lat] for the sign on the map: the junction, or the middle of the changed edges."""
    if intervention.params.get("node"):
        x, y = junction(net, intervention.params["node"]).getCoord()
    else:
        edges = [net.getEdge(e) for r in rows for e in r["sumo_edges"] if net.hasEdge(e)]
        shape = [xy for e in edges for xy in e.getShape()]
        x, y = sum(p[0] for p in shape) / len(shape), sum(p[1] for p in shape) / len(shape)
    lon, lat = net.convertXY2LonLat(x, y)
    return [round(lon, 6), round(lat, 6)]


def _write_xml(root: ET.Element, path: Path) -> None:
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
