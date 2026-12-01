"""GTFS -> transit.json converter, on the made-up feed in tests/fixtures/gtfs-mini (no SUMO)."""

import json
import shutil
import zipfile
from datetime import date
from pathlib import Path

import pytest

from simulation import transit
from simulation.transit_gtfs import Feed, GtfsError, convert, main

ROOT = Path(__file__).resolve().parents[2]
FEED = ROOT / "tests" / "fixtures" / "gtfs-mini"
REGION = ROOT / "data" / "regions" / "meden-rudnik"
TODAY = date(2026, 11, 30)
WEEKDAY, WEEKEND, REMOVED, ADDED = "2026-12-02", "2026-12-05", "2026-12-10", "2026-12-25"


@pytest.fixture
def region(tmp_path):
    """A region folder with the real template and region.json, so tests can write into it."""
    for name in ("transit.json", "region.json"):
        shutil.copy(REGION / name, tmp_path / name)
    return tmp_path


def run(region, day, feed=FEED, out=None):
    out = out or region / "out.json"
    code = main([str(feed), str(region), "--date", day, "--out", str(out)])
    return code, out


def by_id(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data, {line["id"]: line for line in data["lines"]}


def test_weekday_gives_the_four_template_lines_with_gtfs_stops_and_times(region, capsys):
    code, out = run(region, WEEKDAY)
    assert code == 0
    data, lines = by_id(out)
    assert list(lines) == ["9:centre", "Б12:centre", "9:terminal", "Б12:terminal"]
    codes = {k: [s["id"] for s in v["stops"]] for k, v in lines.items()}
    assert codes == {
        "9:centre": ["3Б", "М11А", "М12А"],
        "Б12:centre": ["М11А", "М12А"],
        "9:terminal": ["М12Б", "М11Б", "3А"],
        "Б12:terminal": ["М12Б", "М11Б"],
    }
    # the 24:10:00 trip is gone, the rest are the times at the first stop in the area
    assert lines["9:centre"]["departures"] == ["07:05:10", "07:35:45", "08:20:00"]
    # the 08:30:15 trip skips М11Б: it is left out, not simulated with a stop it doesn't make
    assert lines["9:terminal"]["departures"] == ["07:10:20", "07:50:00"]
    assert lines["Б12:centre"]["departures"] == ["07:20:05", "08:05:30", "08:45:00"]
    assert lines["Б12:terminal"]["departures"] == ["07:40:40", "08:25:25"]
    for line in lines.values():
        assert line["enter_offset_s"] == 0
        assert line["departures_are"].startswith("time at the first stop")
        assert "segments_before_enter" not in line and "segments_note" not in line
        assert all("osm_node" not in s for s in line["stops"])
    template = {l["id"]: l for l in json.loads((REGION / "transit.json").read_text(encoding="utf-8"))["lines"]}
    for lid, line in lines.items():  # lines, ends and stop positions come from the template/feed unchanged
        assert (line["line"], line["direction"], line["enter"], line["leave"]) == tuple(template[lid][k] for k in ("line", "direction", "enter", "leave"))
        assert [(s["lat"], s["lon"]) for s in line["stops"]] == [(s["lat"], s["lon"]) for s in template[lid]["stops"]]
    assert data["source"]["kind"] == "gtfs"
    assert data["source"]["feed_version"] == "test-2026-12-01"
    assert data["source"]["feed_start_date"] == "2026-12-01"
    assert "test-2026-12-01" in data["source"]["label"] and WEEKDAY in data["source"]["label"]
    assert data["clock_at_model_zero"] == "07:30" and data["dwell_s"] == 20
    # the label names the feed's own (made-up) agency, never БургасБус for a test feed
    assert "Тестов превозвач" in data["source"]["label"] and "Бургасбус" not in data["source"]["label"]
    assert "Бургасбус" not in data["source"]["attribution"]
    # every trip left out is recorded in the output, not only on stderr
    notes = " | ".join(data["source"]["conversion_notes"])
    assert "9:terminal: 1 trip(s) with other stops" in notes
    assert "9:centre: 1 trip(s) at 24:00:00 or later" in notes
    assert "route 99: passes the study area" in notes
    assert "enter_offset_rule" not in data
    loaded = transit.load(out)
    # window 07:30-08:30: 9c 07:35:45, 08:20:00; 9t 07:50:00; Б12c 08:05:30; Б12t 07:40:40, 08:25:25
    assert len(loaded.buses(3600)) == 6
    assert "Wrote" not in capsys.readouterr().out  # the report goes to stderr only


def test_weekend_gives_only_the_weekend_trips(region):
    _, out = run(region, WEEKEND)
    _, lines = by_id(out)
    assert {k: v["departures"] for k, v in lines.items()} == {
        "9:centre": ["08:10:00"], "Б12:centre": ["08:15:00"], "9:terminal": ["08:40:00"], "Б12:terminal": ["08:50:00"],
    }


def test_calendar_dates_remove_exactly_one_trip(region):
    _, out = run(region, REMOVED)
    _, lines = by_id(out)
    assert lines["Б12:centre"]["departures"] == ["07:20:05", "08:05:30"]  # 08:45:00 is gone
    assert lines["9:centre"]["departures"] == ["07:05:10", "07:35:45", "08:20:00"]
    assert lines["Б12:terminal"]["departures"] == ["07:40:40", "08:25:25"]


def test_calendar_dates_can_add_a_service(region):
    _, out = run(region, ADDED)
    _, lines = by_id(out)
    assert lines["9:centre"]["departures"] == ["07:05:10", "07:35:45", "08:00:00", "08:20:00"]


def test_other_route_is_reported_not_added(region, capsys):
    code, out = run(region, WEEKDAY)
    err = capsys.readouterr().err
    assert code == 0
    assert "route 99: 1 trip(s) with stops in the study area, not in the template" in err
    data, _ = by_id(out)
    assert all(line["line"] in ("9", "Б12") for line in data["lines"])


def test_report_counts_trips_outside_the_area_disagreeing_trips_and_late_trips(region, capsys):
    run(region, WEEKDAY)
    err = capsys.readouterr().err
    assert "route 9: 1 trip(s) have no stop in the study area" in err
    assert "line 9:terminal: trips disagree" in err and "2x [М12Б, М11Б, 3А]" in err
    assert "line 9:centre: 1 trip(s) at 24:00:00 or later are left out" in err and "24:10:00" in err
    assert "outside any morning window" in err


def test_template_line_without_trips_is_an_error_and_writes_nothing(region, tmp_path, capsys):
    feed = tmp_path / "feed"
    shutil.copytree(FEED, feed)
    trips = (feed / "trips.txt").read_text(encoding="utf-8").splitlines()
    (feed / "trips.txt").write_text("\n".join(l for l in trips if not l.startswith("RB12")) + "\n", encoding="utf-8")
    code, out = run(region, WEEKDAY, feed=feed)
    assert code != 0 and not out.exists()
    assert "Б12:centre" in capsys.readouterr().err


def test_no_service_on_the_day_is_an_error(region, capsys):
    code, out = run(region, "2027-06-01")
    assert code != 0 and not out.exists()
    assert "no service runs on 2027-06-01" in capsys.readouterr().err


def test_default_output_is_the_region_transit_json(region):
    assert main([str(FEED), str(region), "--date", WEEKDAY]) == 0
    assert json.loads((region / "transit.json").read_text(encoding="utf-8"))["source"]["kind"] == "gtfs"


def test_zip_with_bom_and_subfolder_reads_the_same(region, tmp_path):
    archive = tmp_path / "feed.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for path in FEED.glob("*.txt"):
            z.writestr(f"gtfs/{path.name}", b"\xef\xbb\xbf" + path.read_bytes())
    _, from_zip = by_id(run(region, WEEKDAY, feed=archive)[1])
    _, from_dir = by_id(run(region, WEEKDAY, out=region / "dir.json")[1])
    assert from_zip == from_dir


def test_convert_uses_stop_id_when_the_code_is_empty(region):
    feed = Feed(FEED)
    stops = {"X": ("", "n", (1.0, 2.0)), "Y": ("К1", "n", (1.0, 2.0))}
    from simulation.transit_gtfs import _stop_id
    assert (_stop_id(stops, "X"), _stop_id(stops, "Y")) == ("X", "К1")
    result, _ = convert(feed, region, date.fromisoformat(WEEKDAY), TODAY)
    assert result["source"]["read_on"] == "2026-11-30"


def test_transit_load_accepts_seconds_and_still_rejects_other_clocks(region, tmp_path):
    def load_with(departure):
        data = json.loads((REGION / "transit.json").read_text(encoding="utf-8"))
        data["lines"][0]["departures"] = [departure]
        path = tmp_path / "t.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return transit.load(path)

    loaded = load_with("07:35:45")
    assert loaded.lines[0].departures == ("07:35:45",)
    first = [b for b in loaded.buses(3600) if b.line.id == loaded.lines[0].id]
    assert [b.depart_s for b in first] == [345 + 945]  # 07:35:45 is 345 s after 07:30:00, plus the line's offset
    for bad in ("7:35", "24:00:00", "07:35:60"):
        with pytest.raises(transit.TransitError):
            load_with(bad)


def test_model_zero_takes_minutes_only_as_the_contract_does(tmp_path):
    # Departures may carry seconds; clock_at_model_zero may not (the contract's pattern is HH:MM).
    data = json.loads((REGION / "transit.json").read_text(encoding="utf-8"))
    data["clock_at_model_zero"] = "07:30:00"
    path = tmp_path / "transit.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(transit.TransitError):
        transit.load(path)


def test_a_malformed_number_gives_an_error_not_a_traceback(region, tmp_path, capsys):
    feed = tmp_path / "feed"
    shutil.copytree(FEED, feed)
    times = feed / "stop_times.txt"
    lines = times.read_text(encoding="utf-8").splitlines()
    head = lines[0].split(",")
    row = lines[1].split(",")
    row[head.index("stop_sequence")] = "3a"
    lines[1] = ",".join(row)
    times.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, out = run(region, WEEKDAY, feed=feed)
    assert code == 1 and not out.exists()
    assert "ERROR" in capsys.readouterr().err
