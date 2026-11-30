"""Bus lines from transit.json: loading, validation, the timetable window, null handling (no SUMO needed)."""

import copy
import json
from pathlib import Path

import pytest

from simulation import transit as tr

REAL_FILE = Path(__file__).resolve().parents[2] / "data" / "regions" / "meden-rudnik" / "transit.json"


@pytest.fixture
def raw():
    """A fresh, editable copy of the real transit.json."""
    return json.loads(REAL_FILE.read_text(encoding="utf-8"))


def write_and_load(tmp_path, data):
    path = tmp_path / "transit.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return tr.load(path)


# --- 1. the real file -------------------------------------------------------------------


def test_real_file_gives_the_expected_buses_in_the_first_hour():
    transit = tr.load(REAL_FILE)
    buses = transit.buses(3600)
    per_line = {line.id: sum(1 for b in buses if b.line is line) for line in transit.lines}
    assert per_line == {"9:centre": 5, "Б12:centre": 4, "9:terminal": 5, "Б12:terminal": 4}
    assert len(buses) == 18


def test_bus_times_follow_the_timetable_by_hand():
    transit = tr.load(REAL_FILE)
    by_line = {}
    for bus in transit.buses(3600):
        by_line.setdefault(bus.line.id, []).append(bus.depart_s)
    # clock_at_model_zero is 07:30 = 27000 s.
    # 9:centre: 07:20 (26400) + 945 s offset - 27000 = 345 s is the first bus inside the window.
    assert by_line["9:centre"][0] == 26400 + 945 - 27000 == 345
    # Б12:terminal: 07:00 (25200) + 1935 s - 27000 = 135 s.
    assert by_line["Б12:terminal"][0] == 25200 + 1935 - 27000 == 135
    # Every time is the clock time + offset - 07:30, so consecutive buses keep the timetable gaps.
    for line in transit.lines:
        assert all(0 <= t < 3600 for t in by_line[line.id])


def test_bus_ids_are_unique_and_buses_are_sorted_by_departure():
    buses = tr.load(REAL_FILE).buses(3600)
    ids = [b.id for b in buses]
    assert len(ids) == len(set(ids))
    departures = [b.depart_s for b in buses]
    assert departures == sorted(departures)


def test_a_longer_window_never_drops_buses_of_a_shorter_one():
    transit = tr.load(REAL_FILE)
    short = {(b.id, b.depart_s) for b in transit.buses(1800)}
    long = {(b.id, b.depart_s) for b in transit.buses(3600)}
    # Bus ids come from the per-line counter, so the first buses keep their ids and times.
    assert short <= long


# --- 2. load() refuses a malformed file -------------------------------------------------


def _drop(path_in_json):
    def edit(data):
        node = data
        for key in path_in_json[:-1]:
            node = node[key]
        del node[path_in_json[-1]]
    return edit


def _set(path_in_json, value):
    def edit(data):
        node = data
        for key in path_in_json[:-1]:
            node = node[key]
        node[path_in_json[-1]] = value
    return edit


def _duplicate_line(data):
    data["lines"][1]["id"] = data["lines"][0]["id"]


def _duplicate_stop(data):
    stops = data["lines"][0]["stops"]
    stops[1]["id"] = stops[0]["id"]


BAD_FILES = {
    "missing dwell_s": _drop(["dwell_s"]),
    "missing lines": _drop(["lines"]),
    "missing clock": _drop(["clock_at_model_zero"]),
    "missing line enter": _drop(["lines", 0, "enter"]),
    "missing stop lat": _drop(["lines", 0, "stops", 0, "lat"]),
    "missing source label": _drop(["source", "label"]),
    "clock without leading zero": _set(["clock_at_model_zero"], "7:30"),
    "departure 25:00": _set(["lines", 0, "departures", 0], "25:00"),
    "departure with bad minutes": _set(["lines", 0, "departures", 0], "07:75"),
    "duplicate line ids": _duplicate_line,
    "duplicate stop ids in a line": _duplicate_stop,
    "line without stops": _set(["lines", 0, "stops"], []),
    "source kind unknown": _set(["source", "kind"], "guess"),
    "negative dwell": _set(["dwell_s"], -1),
    "negative enter offset": _set(["lines", 0, "enter_offset_s"], -945),
    "source is not an object": _set(["source"], "burgasbus"),
    "a line is not an object": _set(["lines", 0], "9"),
}


@pytest.mark.parametrize("name", BAD_FILES)
def test_load_rejects_a_malformed_file(name, raw, tmp_path):
    BAD_FILES[name](raw)
    with pytest.raises(tr.TransitError):
        write_and_load(tmp_path, raw)


@pytest.mark.parametrize("kind", ["timetable", "gtfs"])
def test_load_accepts_both_source_kinds(kind, raw, tmp_path):
    raw["source"]["kind"] = kind
    assert write_and_load(tmp_path, raw).source["kind"] == kind


def test_the_same_stop_id_on_two_different_lines_is_fine(raw, tmp_path):
    # Real file: М11А is on both 9:centre and Б12:centre. Only repeats inside one line are errors.
    transit = write_and_load(tmp_path, raw)
    ids = [{s.id for s in line.stops} for line in transit.lines]
    assert ids[0] & ids[1]


# --- 3. window edges --------------------------------------------------------------------


def _single_line_transit(departures, offset=0.0):
    point = tr.Point(42.46, 27.42, 90.0)
    line = tr.Line("L:x", "L", "x", point, point, (tr.Stop("s", "Stop", 42.46, 27.42),), offset, tuple(departures))
    return tr.Transit(source={}, clock_at_model_zero="07:30", dwell_s=20.0, lines=(line,))


def test_a_departure_at_exactly_zero_is_inside_the_window():
    buses = _single_line_transit(["07:30"]).buses(600)
    assert [b.depart_s for b in buses] == [0]


def test_a_departure_at_exactly_the_end_is_outside_the_window():
    # 07:40 is model second 600; the window is [0, 600).
    transit = _single_line_transit(["07:39", "07:40"])
    assert [b.depart_s for b in transit.buses(600)] == [540]
    assert [b.depart_s for b in transit.buses(601)] == [540, 600]


def test_a_negative_model_time_is_outside_the_window():
    # 07:29 is one minute before model zero.
    assert _single_line_transit(["07:29"]).buses(600) == []
    assert [b.depart_s for b in _single_line_transit(["07:29", "07:30"]).buses(600)] == [0]


def test_the_enter_offset_moves_the_bus_into_or_out_of_the_window():
    # A bus leaving the terminal at 07:29 enters the area 90 s later, at model second 30.
    assert [b.depart_s for b in _single_line_transit(["07:29"], offset=90).buses(600)] == [30]
    # A bus leaving the terminal at 07:39 with a 90 s offset enters at 630 and misses a 600 s window.
    assert _single_line_transit(["07:39"], offset=90).buses(600) == []


def test_an_empty_window_has_no_buses():
    assert tr.load(REAL_FILE).buses(0) == []


# --- 4. nulls and quality codes ---------------------------------------------------------


def test_quality_codes_of_no_transit_block_is_empty():
    assert tr.quality_codes(None) == []
    assert tr.quality_reasons(None) == []


def _line(id_, mean, p90, arrived=2, expected=2, missed=0, detour=0.0):
    return {
        "id": id_, "line": id_, "direction": "x",
        "buses": {"expected": expected, "arrived": arrived, "running": 0, "not_departed": 0, "unroutable": 0, "missing": 0},
        "mean_time_s": mean, "p90_time_s": p90, "stops": [], "missed_stops": missed, "detour_m": detour,
    }


def test_quality_codes_count_missed_stops_and_unfinished_buses():
    block = {"lines": [_line("a", 10.0, 12.0, missed=2), _line("b", 10.0, 12.0, arrived=1)]}
    assert tr.quality_codes(block) == [
        {"code": "bus_missed_stop", "count": 2},
        {"code": "bus_incomplete", "count": 1},
    ]
    assert tr.quality_codes({"lines": [_line("a", 10.0, 12.0)]}) == []


def test_compare_gives_null_time_changes_when_either_side_has_no_time():
    base = {"lines": [_line("a", None, None, arrived=0), _line("b", 100.0, 110.0), _line("c", 100.0, 110.0)]}
    variant = {"lines": [_line("a", 120.0, 130.0), _line("b", None, None, arrived=0), _line("c", 130.5, 111.0)]}
    changes = tr.compare(base, variant)
    # null is not 0: a missing time on either side is a missing change, not a change of 120 s or -100 s.
    assert changes["a"]["mean_time_change_s"] is None and changes["a"]["p90_time_change_s"] is None
    assert changes["b"]["mean_time_change_s"] is None and changes["b"]["p90_time_change_s"] is None
    assert changes["c"]["mean_time_change_s"] == 30.5
    assert changes["c"]["p90_time_change_s"] == 1.0


def test_compare_with_both_sides_null_is_null_and_flags_incomplete_buses():
    base = {"lines": [_line("a", None, None, arrived=0)]}
    variant = {"lines": [_line("a", None, None, arrived=0)]}
    change = tr.compare(base, variant)["a"]
    assert change["mean_time_change_s"] is None
    assert change["same_buses_completed"] is False  # nobody arrived on either side


def test_compare_reports_stop_and_detour_changes():
    base = {"lines": [_line("a", 100.0, 100.0)]}
    variant = {"lines": [_line("a", 100.0, 100.0, missed=1, detour=300.04)]}
    change = tr.compare(base, copy.deepcopy(variant))["a"]
    assert change["missed_stops_change"] == 1
    assert change["detour_change_m"] == 300.0
    assert change["same_buses_completed"] is True
