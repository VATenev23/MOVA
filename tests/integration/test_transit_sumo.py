"""Bus lines through the real pipeline (decision 0005): toy network with a map projection,
the switch that keeps car results unchanged, and the real Meden Rudnik network when it is built.
"""

import copy
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import jsonschema
import pytest
import sumolib

from simulation.accounting import ALL_GROUPS
from simulation.contract import SCHEMA_FILE, comparison_document, rule_problems, scenario_entry
from simulation.outputs import read_tripinfo
from simulation.pipeline import NetworkSource, Scenario, SimulationSettings, run_scenario
from simulation.sumo import Sumo, SumoNotFoundError
from simulation import transit as tr

ROOT = Path(__file__).resolve().parents[2]
TWO_ROUTES = ROOT / "data" / "fixtures" / "two-routes"
REAL_TRANSIT = ROOT / "data" / "regions" / "meden-rudnik" / "transit.json"
# The Meden Rudnik network is generated, not in git (python -m simulation.region); it lives in the main checkout.
MAIN_REGION = Path("/Users/valeritenev/Projects/try-the-city/data/regions/meden-rudnik")

try:
    SUMO = Sumo.find()
except SumoNotFoundError:
    # CI sets REQUIRE_SUMO so a broken install fails loudly instead of skipping.
    if os.environ.get("REQUIRE_SUMO"):
        raise
    SUMO = None

pytestmark = pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")

SCHEMA = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
SETTINGS = SimulationSettings(end=1200.0)
RUN_FOLDERS: dict[str, Path] = {}  # filled by the `runs` fixture
SPACING_M = 150.0
COLUMNS, ROWS = 6, 3  # nodes n{col}{row}; the bus line runs along row 0


# --- a toy network with a geo projection ------------------------------------------------


def edge_id(a: str, b: str) -> str:
    return f"{a}_{b}"


def _build_toy(root: Path) -> dict:
    """A 6 x 3 grid of two-way streets 150 m apart near Burgas, a few car trips and ONE bus line.

    The nodes are given as lon/lat and converted with a UTM projection. We then write the network
    back out as plain XML in metres WITH the <location> projection element, because run_scenario
    rebuilds the network from nodes + edges with netconvert and must still know the projection
    (buses are placed by lat/lon).

    The line enters on n00_n10, stops on n10_n20 (stop A) and n30_n40 (stop B), and leaves on
    n40_n50. Edge n20_n30 sits on the route with no stop, so it can be closed to force a detour.
    """
    root.mkdir(parents=True, exist_ok=True)
    lon0, lat0 = 27.42, 42.46
    m_per_deg_lat = 111_200.0
    m_per_deg_lon = m_per_deg_lat * math.cos(math.radians(lat0))
    nodes = [(f"n{i}{j}", lon0 + i * SPACING_M / m_per_deg_lon, lat0 + j * SPACING_M / m_per_deg_lat)
             for i in range(COLUMNS) for j in range(ROWS)]
    names = {n for n, _, _ in nodes}
    pairs = []
    for i in range(COLUMNS):
        for j in range(ROWS):
            for di, dj in ((1, 0), (0, 1)):
                if f"n{i + di}{j + dj}" in names:
                    pairs += [(f"n{i}{j}", f"n{i + di}{j + dj}"), (f"n{i + di}{j + dj}", f"n{i}{j}")]
    (root / "geo.nod.xml").write_text(
        "<nodes>" + "".join(f'<node id="{n}" x="{x:.7f}" y="{y:.7f}" type="priority"/>' for n, x, y in nodes) + "</nodes>",
        encoding="utf-8")
    (root / "geo.edg.xml").write_text(
        "<edges>" + "".join(f'<edge id="{edge_id(a, b)}" from="{a}" to="{b}" numLanes="1" speed="13.89"/>'
                            for a, b in pairs) + "</edges>", encoding="utf-8")
    SUMO.run("netconvert", ["--node-files", "geo.nod.xml", "--edge-files", "geo.edg.xml", "--proj.utm",
                            "--plain-output-prefix", "plain", "--output-file", "geo.net.xml"], cwd=root)
    nodes_file, edges_file = root / "network.nod.xml", root / "network.edg.xml"
    (root / "plain.nod.xml").replace(nodes_file)
    (root / "plain.edg.xml").replace(edges_file)

    # Cars: eight along the bus street and four back. Same format as the stage 0 fixture.
    trips = ["<routes>"]
    for n in range(8):
        trips.append(f'<trip id="car_{n}" depart="{5 + 20 * n}" from="{edge_id("n00", "n10")}" '
                     f'to="{edge_id("n40", "n50")}" departLane="best">'
                     f'<param key="group" value="east"/></trip>')
    for n in range(4):
        trips.append(f'<trip id="back_{n}" depart="{10 + 30 * n}" from="{edge_id("n50", "n40")}" '
                     f'to="{edge_id("n10", "n00")}" departLane="best">'
                     f'<param key="group" value="west"/></trip>')
    trips.append("</routes>")
    trips_file = root / "trips.xml"
    trips_file.write_text("\n".join(trips), encoding="utf-8")

    # Bus points come from the projected network, so they are exactly where the streets are.
    net = sumolib.net.readNet(str(root / "geo.net.xml"))

    def lonlat(edge: str, along: float, right_m: float) -> tuple[float, float]:
        shape = net.getEdge(edge).getShape()
        (x1, y1), (x2, y2) = shape[0], shape[-1]
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        # The right-hand side of the direction of travel is (uy, -ux). The edge centre line is the
        # road's middle; the platform stands `right_m` metres to the right of it.
        x, y = x1 + ux * length * along + uy * right_m, y1 + uy * length * along - ux * right_m
        return net.convertXY2LonLat(x, y)

    def point(edge, along, heading):
        lon, lat = lonlat(edge, along, 0.0)
        return {"lat": lat, "lon": lon, "heading_deg": heading}

    def stop(stop_id, edge):
        lon, lat = lonlat(edge, 0.5, 5.0)  # 5 m to the RIGHT of the street, travelling east
        return {"id": stop_id, "name": f"Stop {stop_id}", "lat": lat, "lon": lon}

    transit = {
        "source": {"kind": "timetable", "label": "toy timetable", "attribution": "test"},
        "clock_at_model_zero": "07:30",
        "dwell_s": 20,
        "lines": [{
            "id": "T:east", "line": "T", "direction": "east",
            "enter": point(edge_id("n00", "n10"), 0.5, 90),
            "leave": point(edge_id("n40", "n50"), 0.5, 90),
            "stops": [stop("A", edge_id("n10", "n20")), stop("B", edge_id("n30", "n40"))],
            "departures": ["07:30", "07:34", "07:38"],  # model seconds 0, 240, 480
            "enter_offset_s": 0,
        }],
    }
    transit_file = root / "transit.json"
    transit_file.write_text(json.dumps(transit), encoding="utf-8")
    return {"nodes": nodes_file, "edges": edges_file, "trips": trips_file, "transit": transit_file,
            "cars": 12, "buses": 3}


@pytest.fixture(scope="module")
def toy(tmp_path_factory):
    return _build_toy(tmp_path_factory.mktemp("toy"))


def source_of(toy, with_buses=True) -> NetworkSource:
    return NetworkSource(nodes=toy["nodes"], edges=toy["edges"], trips=toy["trips"],
                         transit=toy["transit"] if with_buses else None)


def run(toy, key, closed, out, with_buses=True, label=None):
    return run_scenario(SUMO, source_of(toy, with_buses), Scenario(key, label or key, tuple(closed)),
                        SETTINGS, out)


def both_ways(a, b):
    return (edge_id(a, b), edge_id(b, a))


DETOUR_CLOSURE = both_ways("n20", "n30")  # on the route, no stop on it
STOP_B_CLOSURE = both_ways("n30", "n40")  # stop B is on this street; the bus can still go round it


@pytest.fixture(scope="module")
def runs(toy, tmp_path_factory):
    out = tmp_path_factory.mktemp("runs")
    RUN_FOLDERS.update({"A": out / "A", "B": out / "B", "Bmiss": out / "Bmiss"})
    return {
        "A": run(toy, "A", (), out / "A"),
        "B": run(toy, "B", DETOUR_CLOSURE, out / "B"),
        "Bmiss": run(toy, "B", STOP_B_CLOSURE, out / "Bmiss"),
    }


def document(results: dict) -> dict:
    """A comparison document for the given {key: result}, validated against the schema."""
    doc = comparison_document(
        region_id="toy", region_name="toy network with buses, not Burgas", data_level="synthetic fixture",
        source={"run_id": None, "engine_version": SUMO.version(), "application_revision": None,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "input_hashes": {"x": "0" * 64}, "seeds": {"demand": None, "routing": 42, "simulation": 42}},
        end_s=SETTINGS.end, results=results)
    jsonschema.validate(doc, SCHEMA, format_checker=jsonschema.FormatChecker())
    return doc


def line_of(result):
    (line,) = result.transit["lines"]
    return line


def assert_counts_add_up(line):
    b = line["buses"]
    assert b["arrived"] + b["running"] + b["not_departed"] + b["unroutable"] + b["missing"] == b["expected"]


# --- 1-4. the toy scenarios -------------------------------------------------------------


def test_baseline_buses_all_arrive_and_serve_every_stop(runs, toy):
    a = runs["A"]
    line = line_of(a)
    assert line["id"] == "T:east"
    assert line["buses"]["expected"] == toy["buses"]
    assert line["buses"]["arrived"] == line["buses"]["expected"]
    assert_counts_add_up(line)
    assert [s["served"] for s in line["stops"]] == [True, True]
    assert line["missed_stops"] == 0
    assert line["detour_m"] == 0  # A is the reference for the detour
    assert line["mean_time_s"] is not None and line["p90_time_s"] is not None
    assert a.quality_passed, a.quality_reasons
    entry = scenario_entry(a)
    assert entry["quality"]["passed"] and entry["quality"]["reasons"] == []
    assert entry["transit"] == a.transit
    document({"A": a})  # schema + (below) rules


def test_closing_a_street_without_a_stop_makes_the_buses_detour(runs):
    line = line_of(runs["B"])
    assert line["buses"]["arrived"] == line["buses"]["expected"]
    assert [s["served"] for s in line["stops"]] == [True, True]
    assert line["missed_stops"] == 0
    # Round the closed block through the row above: 3 streets (450 m) instead of 1 (150 m).
    assert line["detour_m"] > 0
    assert line["detour_m"] == pytest.approx(300, abs=15)
    assert runs["B"].quality_passed, runs["B"].quality_reasons


def test_closing_the_street_of_a_stop_misses_that_stop_but_the_buses_arrive(runs):
    b = runs["Bmiss"]
    line = line_of(b)
    assert [s["served"] for s in line["stops"]] == [True, False]
    assert line["missed_stops"] == 1
    assert line["buses"]["arrived"] == line["buses"]["expected"]  # the line still gets out of the area
    assert line["detour_m"] > 0
    # Missing a stop is a quality failure, so this scenario is never recommended.
    assert not b.quality_passed
    assert "1 bus stops can't be reached" in b.quality_reasons
    reasons = scenario_entry(b)["quality"]["reasons"]
    assert {"code": "bus_missed_stop", "count": 1} in reasons
    assert not any(r["code"] == "bus_incomplete" for r in reasons)
    assert scenario_entry(b)["quality"]["passed"] is False
    doc = document({"A": runs["A"], "B": b})
    assert rule_problems(doc) == []  # a failed quality is allowed; a broken rule is not


def test_the_same_buses_run_in_every_scenario(runs):
    expected = {key: line_of(r)["buses"]["expected"] for key, r in runs.items()}
    assert len(set(expected.values())) == 1
    for a_key, b_key in (("A", "B"), ("A", "Bmiss")):
        doc = document({"A": runs[a_key], "B": runs[b_key]})
        assert rule_problems(doc) == []
        (comparison,) = doc["comparisons"]
        assert "transit" in comparison
        change = comparison["transit"]["T:east"]
        assert change["same_buses_completed"] is True
        assert change["detour_change_m"] == line_of(runs[b_key])["detour_m"]
    doc_ab = document({"A": runs["A"], "B": runs["B"]})
    assert doc_ab["comparisons"][0]["transit"]["T:east"]["missed_stops_change"] == 0


def test_the_bus_trips_are_identical_in_every_scenario(runs):
    # The routes differ between scenarios, but who departs when must not: same ids, same times, same stops
    # asked of the bus (the stop list may be shorter where a stop is missed, never the departures).
    import xml.etree.ElementTree as ET
    seen = {}
    for key, folder in RUN_FOLDERS.items():
        root = ET.parse(folder / tr.TRIPS_FILE).getroot()
        seen[key] = [(t.get("id"), t.get("depart"), t.get("type")) for t in root.iter("trip")]
    assert seen["A"] == seen["B"] == seen["Bmiss"]
    assert [d for _, d, _ in seen["A"]] == ["0.00", "240.00", "480.00"]


def test_the_car_counts_exclude_the_buses(runs, toy):
    for result in runs.values():
        m = result.metrics[ALL_GROUPS]
        assert m.expected == toy["cars"]  # 12 cars, not 12 + 3 buses
        assert m.arrived + m.running + m.not_departed + m.unroutable + m.missing == m.expected
        assert not result.unexpected_ids  # bus ids are not "unexpected" cars
        assert set(result.metrics) == {ALL_GROUPS, "east", "west"}  # no bus group among the car groups


def test_closing_one_direction_of_a_stops_street_misses_the_stop(toy, tmp_path):
    # A bus on the other carriageway can't use the platform, so the stop must not move there.
    result = run(toy, "B", (edge_id("n30", "n40"),), tmp_path / "one-way")  # only the eastbound edge
    line = line_of(result)
    # The platform is on the right of the eastbound lane only; with that lane gone no lane qualifies.
    assert [s["served"] for s in line["stops"]] == [True, False]
    assert line["missed_stops"] == 1


def test_closing_the_lines_entry_never_moves_it_to_another_street(toy, tmp_path):
    # The entry edge is found once on the unchanged network. Without it the line
    # can't run: its buses are unroutable and reported, not rerouted elsewhere.
    result = run(toy, "B", both_ways("n00", "n10"), tmp_path / "no-entry")
    line = line_of(result)
    assert line["buses"]["unroutable"] == line["buses"]["expected"] == toy["buses"]
    assert line["missed_stops"] == 2
    codes = {r["code"] for r in scenario_entry(result)["quality"]["reasons"]}
    assert {"bus_missed_stop", "bus_incomplete"} <= codes


def test_with_buses_on_the_emissions_are_still_cars_only(runs):
    # The totals are labelled with the passenger car class, so buses must not be in them.
    root = ET.parse(RUN_FOLDERS["A"] / "tripinfo.xml").getroot()
    car_m = sum(float(t.get("routeLength")) for t in root.iter("tripinfo") if not t.get("id").startswith("bus_"))
    assert runs["A"].emissions["vehicle_km"] == round(car_m / 1000, 3)
    # and the street numbers count cars only too
    edgedata = (RUN_FOLDERS["A"] / "edgedata.add.xml").read_text(encoding="utf-8")
    assert 'vTypes="DEFAULT_VEHTYPE"' in edgedata


# --- 5. the switch ----------------------------------------------------------------------


def _comparable(result):
    """Everything in a result that must repeat exactly (wall time is a measurement, not a result)."""
    data = result.to_dict()
    data.pop("wall_time_s")
    data.pop("files")  # SHA-256 of files that carry timestamps
    return data


def test_switched_off_the_result_has_no_transit_at_all(toy, tmp_path):
    first = run(toy, "A", (), tmp_path / "one", with_buses=False)
    second = run(toy, "A", (), tmp_path / "two", with_buses=False)
    assert first.transit is None
    assert "transit" not in first.to_dict()
    entry = scenario_entry(first)
    assert "transit" not in entry
    assert not any(r["code"].startswith("bus_") for r in entry["quality"]["reasons"])
    assert not any("bus" in reason for reason in first.quality_reasons)
    # Deterministic: same inputs, same seed, same numbers and the same output files.
    assert _comparable(first) == _comparable(second)
    # The generated files carry timestamps, so compare what SUMO measured per vehicle instead of file hashes.
    assert read_tripinfo(tmp_path / "one" / "tripinfo.xml") == read_tripinfo(tmp_path / "two" / "tripinfo.xml")
    # And nothing bus-related was written or handed to SUMO.
    assert not (tmp_path / "one" / tr.STOPS_FILE).exists()
    assert not (tmp_path / "one" / tr.TRIPS_FILE).exists()
    assert "busstops" not in (tmp_path / "one" / "tools.log").read_text(encoding="utf-8")
    assert "transit" not in json.loads((tmp_path / "one" / "result.json").read_text(encoding="utf-8"))
    doc = document({"A": first, "B": run(toy, "B", DETOUR_CLOSURE, tmp_path / "b", with_buses=False)})
    assert all("transit" not in s for s in doc["scenarios"])
    assert all("transit" not in c for c in doc["comparisons"])
    assert rule_problems(doc) == []


def test_switched_off_on_the_committed_stage0_fixture_is_unchanged_and_repeatable(tmp_path):
    source = NetworkSource.from_dir(TWO_ROUTES)
    assert source.transit is None  # the default is off
    settings = SimulationSettings()
    first = run_scenario(SUMO, source, Scenario("B", "B", ("main_a",)), settings, tmp_path / "one")
    second = run_scenario(SUMO, source, Scenario("B", "B", ("main_a",)), settings, tmp_path / "two")
    assert "transit" not in first.to_dict() and "transit" not in scenario_entry(first)
    assert [r["code"] for r in scenario_entry(first)["quality"]["reasons"]] == ["unroutable"]
    assert first.metrics == second.metrics
    assert first.teleports == second.teleports
    assert first.time_profile == second.time_profile
    assert _comparable(first) == _comparable(second)
    # The known stage 0 numbers: 200 through trips arrive on the detour, the 20 spur trips are unroutable.
    assert first.metrics[ALL_GROUPS].expected == 220
    assert first.metrics["in->spur"].unroutable == 20


def test_switching_buses_on_does_not_change_the_car_demand(toy, runs, tmp_path):
    off = run(toy, "A", (), tmp_path / "off", with_buses=False)
    on = runs["A"]
    # Same cars are expected; the buses themselves are not counted among them.
    assert off.metrics[ALL_GROUPS].expected == on.metrics[ALL_GROUPS].expected == toy["cars"]
    assert off.metrics[ALL_GROUPS].arrived == on.metrics[ALL_GROUPS].arrived == toy["cars"]
    assert set(off.metrics) == set(on.metrics)
    assert len(off.time_profile) >= 1 and sum(b["departing"] for b in on.time_profile) == toy["cars"]


# --- 6. Meden Rudnik --------------------------------------------------------------------

REAL_NET, REAL_TRIPS = MAIN_REGION / "generated" / "base.net.xml", MAIN_REGION / "generated" / "trips.xml"


@pytest.mark.skipif(not (REAL_NET.exists() and REAL_TRIPS.exists()), reason="Meden Rudnik network not generated")
def test_meden_rudnik_with_the_real_timetable(tmp_path):
    net = sumolib.net.readNet(str(REAL_NET))
    closed = tuple(sorted(
        e.getID() for e in net.getEdges(withInternal=False)
        if re.sub(r"#.*$", "", e.getID().lstrip("-")) == "332219043"
    ))
    assert closed, "edge 332219043 not found in the network"
    source = NetworkSource(net=REAL_NET, trips=REAL_TRIPS, transit=REAL_TRANSIT)
    settings = SimulationSettings(end=3600.0)
    a = run_scenario(SUMO, source, Scenario("A", "A"), settings, tmp_path / "A")
    b = run_scenario(SUMO, source, Scenario("B", "B", closed), settings, tmp_path / "B")

    for result in (a, b):
        lines = result.transit["lines"]
        assert sum(line["buses"]["expected"] for line in lines) == 18
        assert all(line["buses"]["unroutable"] == 0 for line in lines)
        for line in lines:
            assert_counts_add_up(line)
        # Buses are not cars: the car total is exactly the trips file.
        cars = result.metrics[ALL_GROUPS]
        assert cars.expected == len(re.findall(r"<trip ", REAL_TRIPS.read_text(encoding="utf-8")))
    # The undisturbed network serves every stop of every line.
    assert all(s["served"] for line in a.transit["lines"] for s in line["stops"])
    assert all(line["missed_stops"] == 0 and line["detour_m"] == 0 for line in a.transit["lines"])

    doc = document({"A": a, "B": b})
    assert rule_problems(doc) == []
    assert set(doc["comparisons"][0]["transit"]) == {"9:centre", "Б12:centre", "9:terminal", "Б12:terminal"}
