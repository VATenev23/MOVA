"""Each kind of intervention, applied with real SUMO to a small crossroads (runs in CI).

The crossroads uses OSM-style ids, like an imported network:

             7
             |  way 600 (exit north)
             4 ---------------- 6
             |  way 200   way 500 |
   1 ------- 2 --------------- 3   way 400 between 3 and 6
   way 100   |   way 100
             5  way 300 (south)

Way 100 is the main road (priority 5), the others are side streets. Without
the left turn 1 -> 2 -> 4, drivers to the north exit go round by 3 and 6.
"""

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from simulation.accounting import ALL_GROUPS
from simulation.interventions import InterventionError, load_catalog
from simulation.pipeline import NetworkSource, Scenario, SimulationSettings, run_scenario
from simulation.sumo import Sumo, SumoNotFoundError

try:
    SUMO = Sumo.find()
except SumoNotFoundError:
    if os.environ.get("REQUIRE_SUMO"):
        raise
    SUMO = None

pytestmark = pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")

NODES = {"1": (-200, 0), "2": (0, 0), "3": (200, 0), "4": (0, 200), "5": (0, -200), "6": (200, 200),
         "7": (0, 400)}
EDGES = [  # id, from, to, priority
    ("100#0", "1", "2", 5), ("-100#0", "2", "1", 5), ("100#1", "2", "3", 5), ("-100#1", "3", "2", 5),
    ("200", "2", "4", 3), ("-200", "4", "2", 3), ("300", "5", "2", 3), ("-300", "2", "5", 3),
    ("400", "3", "6", 3), ("-400", "6", "3", 3), ("500", "6", "4", 3), ("-500", "4", "6", 3),
    ("600", "4", "7", 3), ("-600", "7", "4", 3),
]
TRIPS = [("100#0", "600"), ("300", "100#1"), ("-600", "-100#0"), ("300", "600")]

CATALOG = {
    "items": [
        {"id": "L1", "label": "Светофар", "kind": "traffic_light", "changes_routes": False,
         "node": "2", "favoured_way": 300, "cycle_s": 60,
         "variants": {"a": {"label": "Светофар (25 % за юг)", "favoured_green_share": 0.25}}},
        {"id": "P1", "label": "Предимство север-юг", "kind": "priority", "changes_routes": False,
         "path_osm_nodes": ["5", "2", "4"], "priority": 6},
        {"id": "S1", "label": "30 км/ч на север", "kind": "speed", "changes_routes": True,
         "speed_m_s": 8.33, "ways": [{"osm_way": 200}]},
        {"id": "T1", "label": "Забрана за ляв завой", "kind": "turn_ban", "changes_routes": True,
         "node": "2", "from_osm_way": 100, "from_osm_node": "1", "to_osm_way": 200},
        {"id": "T2", "label": "Забрана без посока", "kind": "turn_ban", "changes_routes": True,
         "node": "2", "from_osm_way": 100, "to_osm_way": 200},
        {"id": "X1", "label": "Липсващ възел", "kind": "turn_ban", "changes_routes": True,
         "node": "99", "from_osm_way": 100, "to_osm_way": 200},
    ],
    "excluded_pairs": [],
}


@pytest.fixture(scope="module")
def crossroads(tmp_path_factory):
    folder = tmp_path_factory.mktemp("crossroads")
    nodes = ET.Element("nodes")
    for node_id, (x, y) in NODES.items():
        ET.SubElement(nodes, "node", {"id": node_id, "x": str(x), "y": str(y)})
    ET.ElementTree(nodes).write(folder / "network.nod.xml")
    edges = ET.Element("edges")
    for edge_id, start, end, priority in EDGES:
        ET.SubElement(edges, "edge", {"id": edge_id, "from": start, "to": end, "priority": str(priority),
                                      "numLanes": "1", "speed": "13.89"})
    ET.ElementTree(edges).write(folder / "network.edg.xml")
    routes = ET.Element("routes")
    for i in range(40):
        start, end = TRIPS[i % len(TRIPS)]
        ET.SubElement(routes, "trip", {"id": f"t{i:02d}", "depart": f"{i * 10}.0", "from": start, "to": end})
    ET.ElementTree(routes).write(folder / "trips.xml")
    (folder / "interventions.json").write_text(json.dumps(CATALOG, ensure_ascii=False), encoding="utf-8")
    return folder


def run(crossroads: Path, out: Path, codes: list[str]):
    catalog = load_catalog(crossroads / "interventions.json")
    scenario = Scenario("C", "+".join(codes), interventions=catalog.pick(codes))
    return run_scenario(SUMO, NetworkSource.from_dir(crossroads), scenario, SimulationSettings(end=1200), out)


def routes(out: Path) -> dict[str, list[str]]:
    return {v.get("id"): v.find("route").get("edges").split()
            for v in ET.parse(out / "routes.rou.xml").getroot().iter("vehicle")}


def assert_every_trip_arrives(result):
    m = result.metrics[ALL_GROUPS]
    assert (m.expected, m.arrived) == (40, 40)
    assert result.quality_passed, result.quality_reasons


def test_traffic_light_runs_our_program(crossroads, tmp_path):
    result = run(crossroads, tmp_path, ["L1a"])
    assert_every_trip_arrives(result)
    [row] = result.patch.table
    assert row["sumo_junction"] == "2" and row["sumo_edges"] == ["300"]
    assert row["program"]["cycle_s"] == 60
    # The switch log proves SUMO ran program L1a, not netconvert's default.
    log = ET.parse(tmp_path / "tls-switches-L1a.xml").getroot()
    assert {s.get("programID") for s in log.iter("tlsSwitch")} == {"L1a"}
    south = [float(s.get("duration")) for s in log.iter("tlsSwitch") if s.get("fromLane").startswith("300_")]
    assert max(south) == row["program"]["favoured_green_s"]


def test_priority_gives_the_side_street_right_of_way(crossroads, tmp_path):
    result = run(crossroads, tmp_path, ["P1"])
    assert_every_trip_arrives(result)
    assert result.patch.table[0]["sumo_edges"] == ["300", "200"]
    patched = ET.parse(tmp_path / "scenario.net.xml").getroot()
    states = {c.get("state") for c in patched.iter("connection") if (c.get("from"), c.get("to")) == ("300", "200")}
    assert states == {"M"}


def test_speed_limit_is_on_every_lane_of_the_way(crossroads, tmp_path):
    result = run(crossroads, tmp_path, ["S1"])
    assert_every_trip_arrives(result)
    patched = ET.parse(tmp_path / "scenario.net.xml").getroot()
    speeds = {lane.get("speed") for e in patched.iter("edge") if e.get("id") in ("200", "-200") for lane in e}
    assert speeds == {"8.33"}


def test_turn_ban_sends_drivers_the_long_way(crossroads, tmp_path):
    result = run(crossroads, tmp_path, ["T1"])
    assert_every_trip_arrives(result)
    assert result.patch.deleted_connections == [("100#0", "200")]
    turned = {tuple(edges) for edges in routes(tmp_path).values() if edges[0] == "100#0"}
    assert turned == {("100#0", "100#1", "400", "500", "600")}


def test_two_items_together_and_the_table_is_written(crossroads, tmp_path):
    result = run(crossroads, tmp_path, ["L1a", "T1"])
    assert_every_trip_arrives(result)
    table = json.loads((tmp_path / "interventions.json").read_text(encoding="utf-8"))
    assert table["interventions"] == ["L1a", "T1"]
    assert [row["intervention"] for row in table["table"]] == ["L1a", "T1"]
    saved = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert [i["code"] for i in saved["interventions"]] == ["L1a", "T1"]


def test_a_missing_place_stops_the_run(crossroads, tmp_path):
    with pytest.raises(InterventionError, match="X1: OSM node 99"):
        run(crossroads, tmp_path, ["X1"])


def test_a_turn_ban_must_say_which_side_on_a_through_street(crossroads, tmp_path):
    # Way 100 comes into junction 2 from 1 and from 3: banning "100 -> 200"
    # would also ban the right turn from 3, so the item is refused.
    with pytest.raises(InterventionError, match="on 2 edges"):
        run(crossroads, tmp_path, ["T2"])
