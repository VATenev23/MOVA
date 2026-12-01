"""SUMO's emission estimate for a run (packages/contracts, "Emissions").

Every vehicle gets SUMO's emissions device, which only measures and never
changes how anyone drives. SUMO's default passenger car is HBEFA4 petrol
Euro-4, and it reports milligrams. This is a model estimate, not a
measurement, and the contract says so.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

EMISSIONS_EDGEDATA = "edgedata-emissions.xml"
EMISSION_CLASS = "HBEFA4/PC_petrol_Euro-4"  # SUMO 1.28's default passenger car (checked in its emission output)
PETROL_KG_PER_L = 0.745
SUMO_OPTIONS = ["--device.emissions.probability", "1"]


def edgedata_definition(vtypes: str | None = None) -> str:
    """The <edgeData> line that makes SUMO write CO2 per edge for the whole run.

    `vtypes` limits it to those vehicle types (cars only when buses are switched on).
    """
    only = f' vTypes="{vtypes}"' if vtypes else ""
    return f'<edgeData id="emissions" type="emissions" file="{EMISSIONS_EDGEDATA}" excludeEmpty="true"{only}/>'


def totals(tripinfo_file: Path, all_arrived: bool, teleports: int, exclude: frozenset[str] = frozenset()) -> dict:
    """CO2, fuel and distance of every vehicle in the tripinfo, unfinished ones included.

    `exclude` leaves out vehicle ids (the buses), so the totals stay those of
    the passenger car class they are labelled with.

    A trip that didn't finish, or a teleport (the car skips part of its route),
    means part of the driving isn't counted: then the totals are a lower bound.
    """
    co2_mg = fuel_mg = distance_m = 0.0
    for trip in ET.parse(tripinfo_file).getroot().iter("tripinfo"):
        if trip.get("id") in exclude:
            continue
        distance_m += max(float(trip.get("routeLength", 0)), 0.0)
        emissions = trip.find("emissions")
        if emissions is not None:
            co2_mg += float(emissions.get("CO2_abs", 0))
            fuel_mg += float(emissions.get("fuel_abs", 0))
    return {
        "co2_kg": round(co2_mg / 1e6, 3),
        "fuel_l": round(fuel_mg / 1e6 / PETROL_KG_PER_L, 3),
        "vehicle_km": round(distance_m / 1000, 3),
        "emission_class": EMISSION_CLASS,
        "is_lower_bound": not all_arrived or teleports > 0,
    }


def co2_per_edge(path: Path) -> dict[str, float]:
    """CO2 in kg on each edge for the whole run, from the emissions edgeData."""
    if not path.exists():
        return {}
    return {el.get("id"): round(float(el.get("CO2_abs", 0)) / 1e6, 4)
            for el in ET.parse(path).getroot().iter("edge")}
