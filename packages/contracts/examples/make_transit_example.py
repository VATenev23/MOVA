"""Build packages/contracts/examples/comparison.transit.example.json.

Run from the repo root:
  python packages/contracts/examples/make_transit_example.py \
    data/regions/meden-rudnik/generated/base.net.xml \
    data/regions/meden-rudnik/fixtures/comparison.v1.json \
    packages/contracts/examples/comparison.transit.example.json

The A/B part is the real Меден рудник fixture. The bus geometry is routed on the
real network along the streets of lines 9/Б12 (decision 0005). Every bus NUMBER
is invented to exercise each UI state, and the file says so (synthetic_fixture).
"""
import copy
import json
import sys
from pathlib import Path

import sumolib

net_file, fixture, out = map(Path, sys.argv[1:4])
net = sumolib.net.readNet(str(net_file), withInternal=False)


def edge(eid):
    return net.getEdge(eid)


def route(points):
    edges = [edge(points[0])]
    for a, b in zip(points, points[1:]):
        path, _ = net.getShortestPath(edge(a), edge(b), vClass="bus")
        if path is None:
            raise SystemExit(f"no bus path {a} -> {b}")
        edges += path[1:]
    return edges


def lonlat(edges):
    coords = []
    for e in edges:
        for x, y in e.getShape():
            lon, lat = net.convertXY2LonLat(x, y)
            pt = [round(lon, 7), round(lat, 7)]
            if not coords or coords[-1] != pt:
                coords.append(pt)
    return coords


def mid(e):
    shape = e.getShape()
    x, y = shape[len(shape) // 2]
    lon, lat = net.convertXY2LonLat(x, y)
    return [round(lon, 7), round(lat, 7)]


CENTRE = ["1093770199", "1093770210", "332219042#1", "179865747#0", "179865747#1"]
names = lambda es: [e.getName() for e in es]
to_centre = route(CENTRE)
to_terminal = route(["-179865747#1", "332056399", "380278577#0"])
print("to centre:", " → ".join(dict.fromkeys(names(to_centre))), file=sys.stderr)
print("to terminal:", " → ".join(dict.fromkeys(names(to_terminal))), file=sys.stderr)


def stops_on(edges, prefix):
    picks = [edges[0], edges[len(edges) // 2], edges[-1]]
    return [{"id": f"{prefix}{i + 1}", "name": f"Пример: спирка на {e.getName() or e.getID()}", "point": mid(e)}
            for i, e in enumerate(picks)]


stops_c = stops_on(to_centre, "c")
stops_t = stops_on(to_terminal, "t")
geo_c, geo_t = lonlat(to_centre), lonlat(to_terminal)
len_c = sum(e.getLength() for e in to_centre)


def line(lid, number, direction, stops, geom, expected, mean, p90, missed_idx=None, detour=0.0, arrived=None):
    arrived = expected if arrived is None else arrived
    return {
        "id": lid, "line": number, "direction": direction,
        "buses": {"expected": expected, "arrived": arrived, "running": expected - arrived,
                  "not_departed": 0, "unroutable": 0, "missing": 0},
        "mean_time_s": mean, "p90_time_s": p90,
        "stops": [{"id": s["id"], "name": s["name"], "served": i != missed_idx} for i, s in enumerate(stops)],
        "missed_stops": 0 if missed_idx is None else 1,
        "detour_m": detour,
        "geometry": {"type": "LineString", "coordinates": geom},
    }


def stops_geojson(lines_by_stop):
    feats = []
    for s, lids in lines_by_stop:
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": s["point"]},
                      "properties": {"id": s["id"], "name": s["name"], "lines": lids}})
    return {"type": "FeatureCollection", "features": feats}


SOURCE = {
    "kind": "timetable",
    "label": "ПРИМЕР за договора: измислени числа, не са резултат от симулация",
    "attribution": "Източник: „Бургасбус“ ЕООД / Община Бургас",
    "clock_at_model_zero": "07:30",
    "dwell_s": 20,
}
stops_fc = stops_geojson([(s, ["9:centre", "Б12:centre"]) for s in stops_c]
                         + [(s, ["9:terminal", "Б12:terminal"]) for s in stops_t])

A = {"source": SOURCE, "stops_geojson": stops_fc, "lines": [
    line("9:centre", "9", "към центъра", stops_c, geo_c, 4, 212.4, 240.1),
    line("9:terminal", "9", "към Меден рудник", stops_t, geo_t, 4, 198.0, 221.5),
    line("Б12:centre", "Б12", "към центъра", stops_c, geo_c, 4, 215.0, 238.0),
    line("Б12:terminal", "Б12", "към Меден рудник", stops_t, geo_t, 4, 201.3, 230.2),
]}
# B: invented to show every state the UI needs: a slower line, a missed stop,
# a detour, and a bus still running at the end (so mean/P90 cover fewer buses).
B = {"source": SOURCE, "stops_geojson": stops_fc, "lines": [
    line("9:centre", "9", "към центъра", stops_c, geo_c, 4, 250.6, 281.0),
    line("9:terminal", "9", "към Меден рудник", stops_t, geo_t, 4, 199.1, 222.0),
    line("Б12:centre", "Б12", "към центъра", stops_c, geo_c, 4, 262.9, 301.4, detour=184.0, arrived=3),
    line("Б12:terminal", "Б12", "към Меден рудник", stops_t, geo_t, 4, 205.0, 233.8, missed_idx=1),
]}

doc = json.loads(fixture.read_text(encoding="utf-8"))
doc["data_level"] = "synthetic_fixture"
doc["experiment_id"] = None
by_key = {s["key"]: s for s in doc["scenarios"]}
by_key["A"]["transit"] = A
by_key["B"]["transit"] = B
by_key["B"]["quality"] = {"passed": False, "teleports": by_key["B"]["quality"]["teleports"],
                          "reasons": [*by_key["B"]["quality"]["reasons"],
                                      {"code": "bus_missed_stop", "count": 1},
                                      {"code": "bus_incomplete", "count": 1}]}


def change(a, b):
    d = lambda x, y: None if x is None or y is None else round(y - x, 1)
    return {"mean_time_change_s": d(a["mean_time_s"], b["mean_time_s"]),
            "p90_time_change_s": d(a["p90_time_s"], b["p90_time_s"]),
            "missed_stops_change": b["missed_stops"] - a["missed_stops"],
            "detour_change_m": round(b["detour_m"] - a["detour_m"], 1),
            "same_buses_completed": a["buses"]["arrived"] == b["buses"]["arrived"] == a["buses"]["expected"]}


for comp in doc["comparisons"]:
    base = {l["id"]: l for l in by_key[comp["base"]]["transit"]["lines"]}
    var = {l["id"]: l for l in by_key[comp["variant"]]["transit"]["lines"]}
    comp["transit"] = {lid: change(base[lid], var[lid]) for lid in base}

out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"line length to centre: {len_c:.0f} m", file=sys.stderr)
