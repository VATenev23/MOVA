"""Rule 4 of the catalog (decision 0002): every residential zone stays reachable.

A scenario C adds interventions on top of the closure. Before it is
simulated, every origin -> destination pair of the trips that has a route
with the closure alone (B) must still have one with the interventions too.
If an intervention cuts someone off, the candidate is rejected with the
pairs it cuts, before any simulation time is spent on it. The closure itself
is not judged here: B may leave trips without a route, and those are counted
as unroutable like everywhere else.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import sumolib


@dataclass(frozen=True)
class CutPair:
    origin: str  # SUMO edge where the trips start
    destination: str  # SUMO edge where they end
    trips: int
    group: str  # readable origin -> destination group of those trips


class AccessCutError(ValueError):
    """The interventions take away a route that existed with the closure alone."""

    def __init__(self, cuts: list[CutPair]):
        self.cuts = cuts
        lines = [f"{c.trips} trips {c.group} ({c.origin} -> {c.destination})" for c in cuts[:10]]
        more = f"; and {len(cuts) - 10} more pairs" if len(cuts) > 10 else ""
        super().__init__("the interventions cut off " + "; ".join(lines) + more)


def od_pairs(trips_file: Path) -> dict[tuple[str, str], tuple[int, str]]:
    """Distinct (from edge, to edge) of the trips, with how many trips and their group."""
    pairs: dict[tuple[str, str], tuple[int, str]] = {}
    for el in ET.parse(trips_file).getroot().iter("trip"):
        key = (el.attrib["from"], el.attrib["to"])
        params = {p.attrib["key"]: p.attrib["value"] for p in el.iter("param")}
        count, group = pairs.get(key, (0, params.get("group", f"{key[0]}->{key[1]}")))
        pairs[key] = (count + 1, group)
    return pairs


def cut_pairs(before: sumolib.net.Net, after: sumolib.net.Net, trips_file: Path) -> list[CutPair]:
    """Pairs routable in `before` (the closure alone) but not in `after` (closure + interventions).

    Both networks must be read with their connections, so a deleted turn
    counts: sumolib only follows connections that exist.
    """
    cuts = []
    for (origin, destination), (trips, group) in sorted(od_pairs(trips_file).items()):
        if not _routable(before, origin, destination):
            continue  # already without a route in B: counted as unroutable there, not our doing
        if not _routable(after, origin, destination):
            cuts.append(CutPair(origin, destination, trips, group))
    return cuts


def check_access(before: sumolib.net.Net, after: sumolib.net.Net, trips_file: Path) -> None:
    cuts = cut_pairs(before, after, trips_file)
    if cuts:
        raise AccessCutError(cuts)


def _routable(net: sumolib.net.Net, origin: str, destination: str) -> bool:
    if not (net.hasEdge(origin) and net.hasEdge(destination)):
        return False
    path, _ = net.getShortestPath(net.getEdge(origin), net.getEdge(destination), vClass="passenger")
    return path is not None
