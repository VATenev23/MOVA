"""Parsers for the SUMO files we read: input trips, routed vehicles, tripinfo, statistics.

Our own inputs and SUMO's outputs only. ElementTree does not fetch external
entities, which is what we want for XML (brief §14).
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ExpectedTrip:
    """A trip the scenario asks for. Identical across A/B/C."""

    id: str
    group: str  # origin->destination, e.g. "in->out"
    desired_depart: float  # seconds from scenario start


@dataclass(frozen=True)
class TripRecord:
    """One <tripinfo> element. Times in seconds; -1 means 'did not happen'."""

    id: str
    depart: float
    depart_delay: float
    arrival: float
    duration: float


def read_expected_trips(trips_file: Path) -> list[ExpectedTrip]:
    trips = []
    for el in ET.parse(trips_file).getroot().iter("trip"):
        # A <param key="group"> names the group when edge ids aren't readable
        # (real networks); otherwise the group is the trip's from->to edges.
        params = {p.attrib["key"]: p.attrib["value"] for p in el.iter("param")}
        trips.append(
            ExpectedTrip(
                id=el.attrib["id"],
                group=params.get("group", f"{el.attrib['from']}->{el.attrib['to']}"),
                desired_depart=float(el.attrib["depart"]),
            )
        )
    ids = [t.id for t in trips]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate trip ids in {trips_file}")
    return trips


def read_routed_ids(routes_file: Path) -> set[str]:
    """Ids of vehicles duarouter managed to route. Missing ids were unroutable."""
    root = ET.parse(routes_file).getroot()
    return {el.attrib["id"] for el in root.iter("vehicle")}


def read_tripinfo(tripinfo_file: Path) -> list[TripRecord]:
    records = []
    for el in ET.parse(tripinfo_file).getroot().iter("tripinfo"):
        records.append(
            TripRecord(
                id=el.attrib["id"],
                depart=float(el.attrib["depart"]),
                depart_delay=float(el.attrib.get("departDelay", "0")),
                arrival=float(el.attrib["arrival"]),
                duration=float(el.attrib["duration"]),
            )
        )
    return records


def read_teleports(statistics_file: Path) -> int:
    el = ET.parse(statistics_file).getroot().find("teleports")
    return int(el.attrib["total"]) if el is not None else 0
