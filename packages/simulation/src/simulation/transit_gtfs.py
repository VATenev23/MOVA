"""Turn a GTFS feed into a region's transit.json (decision 0005).

    python -m simulation.transit_gtfs <gtfs.zip or folder> <region_dir> [--date YYYY-MM-DD] [--out PATH]

The region's current transit.json is the TEMPLATE: it says which lines exist and
where each one enters and leaves the study area. The feed does not decide that.
From the feed come the stops (codes, names, positions), their order, and each
bus's time at the first stop inside the study area.

Nothing is dropped quietly. A template line with no trips is an error. Trips
that don't pass through the area, can't be given a direction, or disagree with
the line's usual stop order are counted in the report on stderr. Routes of the
feed that pass the area but aren't in the template are listed there too.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from . import transit

DEPARTURES_ARE = "time at the first stop in the study area (GTFS stop_times)"
SOURCE_ATTRIBUTION = "Източник: „Бургасбус“ ЕООД / Община Бургас"
SAME_PLATFORM_M = 30.0  # a feed stop this close to the template's platform of the same code is that platform
DAY = 24 * 3600
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_TIME = re.compile(r"^(\d{1,3}):([0-5]\d):([0-5]\d)$")


class GtfsError(ValueError):
    """The feed can't be converted as designed. Nothing is written."""


# --- reading the feed -----------------------------------------------------------------


class Feed:
    """A GTFS feed in a zip file or a folder."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._zip = None
        if self.path.is_dir():
            self._names = {p.name: p for p in self.path.iterdir() if p.is_file()}
        elif zipfile.is_zipfile(self.path):
            self._zip = zipfile.ZipFile(self.path)
            # Some feeds put the files in a sub-folder of the zip.
            self._names = {n.rsplit("/", 1)[-1]: n for n in self._zip.namelist() if not n.endswith("/")}
        else:
            raise GtfsError(f"{path} is neither a folder nor a zip file")

    def has(self, name: str) -> bool:
        return name in self._names

    def rows(self, name: str, required: bool = True):
        """Rows of one file as dicts of stripped strings. A BOM is dropped (utf-8-sig)."""
        if name not in self._names:
            if required:
                raise GtfsError(f"{self.path}: {name} is missing")
            return
        ref = self._names[name]
        raw = self._zip.open(ref) if self._zip else open(ref, "rb")
        with raw:
            for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")):
                yield {(k or "").strip(): (v or "").strip() for k, v in row.items()}


def _need(row: dict, file: str, *columns: str) -> None:
    for column in columns:
        if column not in row:
            raise GtfsError(f"{file}: column {column} is missing")


def _seconds(text: str, what: str) -> int:
    match = _TIME.match(text)
    if not match:
        raise GtfsError(f"{what}: {text!r} isn't a GTFS time (H:MM:SS)")
    return int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3])


def _clock(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _gtfs_date(text: str, what: str) -> date:
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        raise GtfsError(f"{what}: {text!r} isn't a YYYYMMDD date") from None


# --- the service day ------------------------------------------------------------------


def active_services(feed: Feed, day: date) -> set[str]:
    """service_ids that run on the day: calendar.txt, then the exceptions of calendar_dates.txt."""
    if not feed.has("calendar.txt") and not feed.has("calendar_dates.txt"):
        raise GtfsError("the feed has neither calendar.txt nor calendar_dates.txt")
    services = set()
    for row in feed.rows("calendar.txt", required=False):
        _need(row, "calendar.txt", "service_id", "start_date", "end_date", *_WEEKDAYS)
        start = _gtfs_date(row["start_date"], "calendar.txt start_date")
        end = _gtfs_date(row["end_date"], "calendar.txt end_date")
        if start <= day <= end and row[_WEEKDAYS[day.weekday()]] == "1":
            services.add(row["service_id"])
    for row in feed.rows("calendar_dates.txt", required=False):
        _need(row, "calendar_dates.txt", "service_id", "date", "exception_type")
        if _gtfs_date(row["date"], "calendar_dates.txt date") != day:
            continue
        if row["exception_type"] == "1":
            services.add(row["service_id"])
        elif row["exception_type"] == "2":
            services.discard(row["service_id"])
        else:
            raise GtfsError(f"calendar_dates.txt: exception_type {row['exception_type']!r} must be 1 or 2")
    if not services:
        raise GtfsError(f"no service runs on {day.isoformat()} in this feed")
    return services


# --- the conversion -------------------------------------------------------------------


def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Plain lat/lon distance in degrees, longitude scaled by cos(latitude). Only for comparing."""
    scale = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(a[0] - b[0], (a[1] - b[1]) * scale)


def convert(feed: Feed, region_dir: Path, day: date, today: date) -> tuple[dict, list[str]]:
    """Return (the new transit.json content, report lines for stderr)."""
    region_dir = Path(region_dir)
    template_path = region_dir / "transit.json"
    template = json.loads(template_path.read_text(encoding="utf-8"))
    transit.load(template_path)  # the template itself must be sound
    box = json.loads((region_dir / "region.json").read_text(encoding="utf-8"))["study_area"]["bbox_wgs84"]

    def inside(lat: float, lon: float) -> bool:
        return box["south"] <= lat <= box["north"] and box["west"] <= lon <= box["east"]

    services = active_services(feed, day)

    route_names = {}
    for row in feed.rows("routes.txt"):
        _need(row, "routes.txt", "route_id", "route_short_name")
        route_names[row["route_id"]] = row["route_short_name"] or row.get("route_long_name") or row["route_id"]
    trips = {}  # trip_id -> route short name, for the trips that run on the day
    for row in feed.rows("trips.txt"):
        _need(row, "trips.txt", "route_id", "service_id", "trip_id")
        if row["service_id"] in services:
            if row["route_id"] not in route_names:
                raise GtfsError(f"trips.txt: trip {row['trip_id']} names unknown route {row['route_id']}")
            trips[row["trip_id"]] = route_names[row["route_id"]]

    stops = {}
    for row in feed.rows("stops.txt"):
        _need(row, "stops.txt", "stop_id", "stop_name", "stop_lat", "stop_lon")
        try:
            position = (float(row["stop_lat"]), float(row["stop_lon"]))
        except ValueError:
            position = None  # fine for a station; an error only if a trip stops there
        stops[row["stop_id"]] = (row.get("stop_code", ""), row["stop_name"], position)

    visits = defaultdict(list)  # trip_id -> [(stop_sequence, stop_id, seconds)]
    for row in feed.rows("stop_times.txt"):
        _need(row, "stop_times.txt", "trip_id", "stop_id", "stop_sequence")
        if row["trip_id"] not in trips:
            continue
        label = f"stop_times.txt trip {row['trip_id']} stop {row['stop_id']}"
        if row["stop_id"] not in stops:
            raise GtfsError(f"{label}: stop isn't in stops.txt")
        text = row.get("arrival_time") or row.get("departure_time") or ""
        visits[row["trip_id"]].append((int(row["stop_sequence"]), row["stop_id"], _seconds(text, label) if text else None))

    report = [f"service day {day.isoformat()}: {len(services)} service(s), {len(trips)} trips in the feed run that day"]
    notes = []  # every trip left out, written into the output too (source.conversion_notes)
    template_lines = {line["line"] for line in template["lines"]}
    by_line = defaultdict(list)  # template line id -> [(in-area stop ids, seconds at the first)]
    other_routes = Counter()
    no_area, undecided = Counter(), defaultdict(list)

    for trip_id, name in trips.items():
        in_area = []
        for _, stop_id, seconds in sorted(visits.get(trip_id, [])):
            position = stops[stop_id][2]
            if position is None:
                raise GtfsError(f"trip {trip_id}: stop {stop_id} has no position in stops.txt")
            if inside(*position):
                in_area.append((stop_id, seconds, position))
        if not in_area:
            if name in template_lines:
                no_area[name] += 1
            continue
        if name not in template_lines:
            other_routes[name] += 1
            continue
        first, last = in_area[0][2], in_area[-1][2]
        directions = [
            line for line in template["lines"]
            if line["line"] == name
            and _distance(first, (line["enter"]["lat"], line["enter"]["lon"]))
            < _distance(last, (line["enter"]["lat"], line["enter"]["lon"]))
        ]
        if len(directions) != 1:
            undecided[name].append(trip_id)
            continue
        if in_area[0][1] is None:
            raise GtfsError(f"trip {trip_id}: no arrival or departure time at its first stop in the area ({in_area[0][0]})")
        by_line[directions[0]["id"]].append(([s for s, _, _ in in_area], in_area[0][1]))

    for name, count in sorted(no_area.items()):
        report.append(f"route {name}: {count} trip(s) have no stop in the study area and are not used")
    for name, ids in sorted(undecided.items()):
        notes.append(f"route {name}: {len(ids)} trip(s) without a decidable direction left out")
        report.append(
            f"WARNING route {name}: {len(ids)} trip(s) with a stop in the study area have no decidable direction "
            f"(for example a single stop there) and are NOT used: {', '.join(ids[:5])}"
        )
    for name, count in sorted(other_routes.items()):
        notes.append(f"route {name}: passes the study area, not in the template, not added ({count} trip(s))")
        report.append(f"route {name}: {count} trip(s) with stops in the study area, not in the template, so not added")

    lines = []
    moved = set()  # stops placed on the template's OSM platform node
    for item in template["lines"]:
        used = by_line.get(item["id"])
        if not used:
            raise GtfsError(
                f"template line {item['id']} (route {item['line']}, {item['direction']}) has no matching trips "
                f"on {day.isoformat()}"
            )
        sequences = Counter(tuple(seq) for seq, _ in used)
        sequence = max(sequences, key=lambda s: (sequences[s], len(s)))
        if len(sequences) > 1:
            # A trip with other stops would be simulated with stops it doesn't make (or
            # without ones it does). It is left out and counted, never given the common list.
            parts = "; ".join(f"{n}x [{', '.join(_stop_id(stops, s) for s in seq)}]" for seq, n in sequences.most_common())
            report.append(f"WARNING line {item['id']}: trips disagree on the stops in the area, kept only the "
                          f"most common and LEFT OUT the others: {parts}")
            notes.append(f"{item['id']}: {len(used) - sequences[sequence]} trip(s) with other stops in the area left out")
        times = sorted(seconds for seq, seconds in used if tuple(seq) == sequence)
        kept = [t for t in times if t < DAY]
        later = len(times) - len(kept)
        if later:
            notes.append(f"{item['id']}: {later} trip(s) at 24:00:00 or later left out")
            report.append(
                f"line {item['id']}: {later} trip(s) at 24:00:00 or later are left out "
                f"(outside any morning window): {', '.join(_clock(t) for t in times if t >= DAY)}"
            )
        report.append(f"line {item['id']}: {len(used)} trips, {len(kept)} departures kept, {len(sequence)} stops in the area")
        line = {key: item[key] for key in ("id", "line", "direction", "from_terminal", "enter", "leave") if key in item}
        line["stops"] = []
        placed = {_same_letters(stop["id"]): stop for stop in item["stops"]}
        for stop_id in sequence:
            stop = _stop(stops, stop_id)
            known = placed.get(_same_letters(stop["id"]))
            if known is not None and "osm_node" in known:
                gap = _metres(stop["lat"], stop["lon"], known["lat"], known["lon"])
                if gap <= SAME_PLATFORM_M:
                    # The feed's point is kept nowhere silently: the official code, name and
                    # times stay, only the platform side comes from the template's OSM node.
                    # (The 4 Dec 2026 feed puts both directions of Петко Росен 0.5 m apart.)
                    stop.update(lat=known["lat"], lon=known["lon"], osm_node=known["osm_node"])
                    moved.add(f"{stop['id']} ({gap:.0f} m)")
                else:
                    report.append(f"WARNING line {item['id']}: stop {stop['id']} is {gap:.0f} m from the template's "
                                  f"platform, so the feed's position is used")
            line["stops"].append(stop)
        line["departures"] = [_clock(t) for t in kept]
        line["departures_are"] = DEPARTURES_ARE
        line["enter_offset_s"] = 0
        lines.append(line)

    info = next(iter(feed.rows("feed_info.txt", required=False)), {})
    version = info.get("feed_version", "")
    # The label names the feed's own agency, so a test or foreign feed is never shown as БургасБус data.
    agency_row = next(iter(feed.rows("agency.txt", required=False)), {})
    agency = agency_row.get("agency_name", "") or "неизвестен оператор"
    # The real feed (4 Dec 2026) names itself "Burgas Bus", with a space, and points to burgasbus.info.
    name = "".join(agency.lower().split())
    is_burgasbus = "бургасбус" in name or "burgasbus" in name or "burgasbus.info" in agency_row.get("agency_url", "").lower()
    source = {
        "kind": "gtfs",
        "label": f"GTFS на „{agency}“, версия {version or 'без версия'}, ден {day.isoformat()}",
        "attribution": SOURCE_ATTRIBUTION if is_burgasbus else f"Източник: {agency}",
        "feed_version": version or None,
        "conversion_notes": notes,
    }
    if moved:
        source["stop_positions"] = (
            "official codes, names and times from the GTFS; the platform side of "
            + ", ".join(sorted(moved))
            + " from OpenStreetMap platform nodes (© OpenStreetMap contributors, ODbL), matched by code"
        )
        notes.append("stop positions taken from the OSM platform nodes of the template: " + ", ".join(sorted(moved)))
    for key in ("feed_start_date", "feed_end_date"):
        if info.get(key):
            source[key] = _gtfs_date(info[key], f"feed_info.txt {key}").isoformat()
    source["read_on"] = today.isoformat()
    result = {
        "source": source,
        "clock_at_model_zero": template["clock_at_model_zero"],
        "dwell_s": template["dwell_s"],
        "lines": lines,
    }
    return result, report


LOOKALIKES = str.maketrans("ABEKMHOPCTXaeopcx", "АВЕКМНОРСТХаеорсх")


def _same_letters(code: str) -> str:
    """Only for matching: the 4 Dec 2026 feed writes Резвая as "3A" (Latin A), the template "3А".
    The output keeps the feed's code exactly as it is."""
    return code.translate(LOOKALIKES)


def _metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance on the ground; flat-earth is exact enough inside one district."""
    dy = (lat2 - lat1) * 111_320.0
    dx = (lon2 - lon1) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


def _stop_id(stops: dict, stop_id: str) -> str:
    code = stops[stop_id][0]
    return code or stop_id


def _stop(stops: dict, stop_id: str) -> dict:
    _, name, (lat, lon) = stops[stop_id]
    return {"id": _stop_id(stops, stop_id), "name": name, "lat": lat, "lon": lon}


def write(feed_path: Path, region_dir: Path, out: Path, day: date, today: date) -> list[str]:
    """Convert, check the result by loading it, and only then write it. Returns the report."""
    result, report = convert(Feed(feed_path), region_dir, day, today)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    with tempfile.TemporaryDirectory() as scratch:
        probe = Path(scratch) / "transit.json"
        probe.write_text(text, encoding="utf-8")
        transit.load(probe)  # raises TransitError; nothing has been written yet
    Path(out).write_text(text, encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m simulation.transit_gtfs", description=__doc__.split("\n\n")[0])
    parser.add_argument("gtfs", type=Path, help="GTFS zip file or folder")
    parser.add_argument("region_dir", type=Path, help="region folder with transit.json (the template) and region.json")
    parser.add_argument("--date", type=date.fromisoformat, default=None, help="service day, YYYY-MM-DD (default: today)")
    parser.add_argument("--out", type=Path, default=None, help="output path (default: <region_dir>/transit.json)")
    args = parser.parse_args(argv)
    today = date.today()
    out = args.out or args.region_dir / "transit.json"
    try:
        report = write(args.gtfs, args.region_dir, out, args.date or today, today)
    except (ValueError, OSError, KeyError) as error:  # GtfsError, TransitError and JSONDecodeError are ValueErrors
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    for line in report:
        print(line, file=sys.stderr)
    print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
