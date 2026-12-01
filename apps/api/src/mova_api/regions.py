"""Regions the API can run (brief §13.1): register one from its data folder.

    python -m mova_api.regions add ../../data/regions/meden-rudnik
    python -m mova_api.regions list

`add` reads the folder that `python -m simulation.region` prepared
(region.json, interventions.json, generated/base.net.xml, generated/trips.xml)
and stores what a run needs:

- the input files in the content-addressed store (storage.py), by SHA-256;
- the SUMO edges of the closed OSM way, found in the network (never typed by hand);
- one GeoJSON line per SUMO edge, in WGS84, for the map;
- the intervention catalog, so the API can refuse a choice before any worker runs.

Running it again with changed files updates the region. Experiments already
created keep the hashes they were planned with, so their results stay
reproducible.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from simulation.transit import load as load_transit
from sqlalchemy import text

from . import storage
from .db import get_engine

# region.json describes its data level in words; the database keeps the contract's codes.
DATA_LEVELS = {"synthetic fixture": "synthetic_fixture", "working model": "working_model",
               "validated": "validated"}


class CatalogError(ValueError):
    """A choice of interventions the catalog doesn't allow. The message is shown to the user."""


# --- the catalog (data/regions/<id>/interventions.json, decision 0002) ---

def catalog_codes(catalog: dict) -> dict[str, dict]:
    """Every choosable code ("C1a", "C2", ...) with what the web app needs to show it."""
    codes = {}
    for item in catalog.get("items", []):
        variants = item.get("variants") or {None: {}}
        for variant, extra in variants.items():
            code = item["id"] + (variant or "")
            codes[code] = {
                "code": code,
                "id": item["id"],
                "variant": variant,
                "label": extra.get("label", item["label"]),
                "kind": item["kind"],
                "changes_routes": item["changes_routes"],
                "where": item.get("where"),
            }
    return codes


def check_choice(catalog: dict, codes: list[str]) -> list[str]:
    """The codes in catalog order if they are one item or one agreed pair; CatalogError otherwise.

    The catalog lists the allowed pairs (decision 0002). Anything else, like
    a pair it excludes or three items at once, is refused here, before a job
    exists. The worker checks again with the same file.
    """
    known = catalog_codes(catalog)
    unknown = [c for c in codes if c not in known]
    if unknown:
        raise CatalogError(f"няма такава намеса в каталога: {', '.join(unknown)}")
    if len(set(codes)) != len(codes):
        raise CatalogError("една намеса е избрана два пъти")
    if len(codes) == 2:
        allowed = [set(pair) for pair in catalog.get("pairs", [])]
        if set(codes) not in allowed:
            reason = next((p["reason"] for p in catalog.get("excluded_pairs", [])
                           if {known[c]["id"] for c in codes} == set(p["items"])), None)
            raise CatalogError(f"{' + '.join(codes)} не е разрешена двойка"
                               + (f": {reason}" if reason else ""))
    elif len(codes) > 2:
        raise CatalogError("може една намеса или една разрешена двойка")
    order = list(known)
    return sorted(codes, key=order.index)


# --- registering a region ---

def edges_of_way(edge_ids: list[str], osm_way: int) -> list[str]:
    """SUMO edges made from one OSM way: netconvert names them <way>#<n>, '-' for the reverse.

    The same rule as simulation.netlookup.edges_of_way, so B closes exactly
    what the command line closes.
    """
    pattern = re.compile(rf"-?{osm_way}(#\d+)?")
    edges = sorted(e for e in edge_ids if pattern.fullmatch(e))
    if not edges:
        raise ValueError(f"OSM way {osm_way} is not in the network")
    return edges


def street_geometry(net_file: Path) -> dict:
    """One GeoJSON LineString per SUMO edge, WGS84, rounded like simulation.contract.street_features."""
    import sumolib  # only this command needs it; the API itself doesn't

    net = sumolib.net.readNet(str(net_file))
    if not net.hasGeoProj():
        raise ValueError(f"{net_file.name} has no geo projection: the map can't place its streets")
    features = []
    for edge in sorted(net.getEdges(), key=lambda e: e.getID()):
        coordinates = [[round(lon, 7), round(lat, 7)]
                       for lon, lat in (net.convertXY2LonLat(x, y) for x, y in edge.getShape())]
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coordinates},
            "properties": {"edge_id": edge.getID(), "name": edge.getName() or None,
                           "length_m": round(edge.getLength(), 1)},
        })
    return {"type": "FeatureCollection", "features": features}


def region_config(folder: Path) -> tuple[dict, dict]:
    """Read a prepared region folder. Returns (the regions row, its config); stores the files."""
    region = json.loads((folder / "region.json").read_text(encoding="utf-8"))
    catalog_file = folder / "interventions.json"
    catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
    net, trips = folder / "generated" / "base.net.xml", folder / "generated" / "trips.xml"
    for path in (net, trips):
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing: run `python -m simulation.region` first")

    streets = street_geometry(net)
    edge_ids = [f["properties"]["edge_id"] for f in streets["features"]]
    closure = region["closure"]
    level = next((code for words, code in DATA_LEVELS.items()
                  if region["data_level"].startswith(words)), None)
    if level is None:
        raise ValueError(f"unknown data level {region['data_level']!r}")

    with tempfile.TemporaryDirectory() as tmp:
        streets_file = Path(tmp) / "streets.geojson"
        streets_file.write_text(json.dumps(streets, ensure_ascii=False), encoding="utf-8")
        streets_sha256 = storage.add_input(streets_file)

    config = {
        "closure": {"street": closure["street"], "osm_way": closure["osm_way"],
                    "closed_edges": edges_of_way(edge_ids, closure["osm_way"])},
        "simulation": {"end_s": region["simulation"]["end_s"], "seed": region["simulation"]["seed"]},
        "inputs": [
            {"role": "net", "name": net.name, "sha256": storage.add_input(net)},
            {"role": "trips", "name": trips.name, "sha256": storage.add_input(trips)},
            {"role": "catalog", "name": catalog_file.name, "sha256": storage.add_input(catalog_file)},
        ],
        "streets_sha256": streets_sha256,
        "catalog": catalog,
    }
    transit_file = folder / "transit.json"
    if transit_file.exists():
        # Bus lines (decision 0005). Kept out of `inputs`, so a run without buses
        # gets exactly the inputs it always had; checked here so a bad file fails now.
        transit = load_transit(transit_file)
        config["transit"] = {
            "input": {"role": "transit", "name": transit_file.name, "sha256": storage.add_input(transit_file)},
            "lines": [{"id": line.id, "line": line.line, "direction": line.direction} for line in transit.lines],
        }
    row = {"slug": region["id"], "name": region["name"],
           "bbox": region["study_area"]["bbox_wgs84"], "data_level": level}
    return row, config


def add(folder: Path) -> dict:
    row, config = region_config(folder)
    with get_engine().begin() as db:
        db.execute(text("""
            INSERT INTO regions (slug, name, bbox, data_level, config)
            VALUES (:slug, :name, CAST(:bbox AS jsonb), :data_level, CAST(:config AS jsonb))
            ON CONFLICT (slug) DO UPDATE SET name = excluded.name, bbox = excluded.bbox,
                data_level = excluded.data_level, config = excluded.config
        """), {**row, "bbox": json.dumps(row["bbox"]), "config": json.dumps(config, ensure_ascii=False)})
    return {**row, "closed_edges": config["closure"]["closed_edges"]}


def load(db, slug: str) -> Any:
    """The regions row for a slug, or None."""
    return db.execute(text("SELECT id, slug, name, bbox, data_level, config FROM regions WHERE slug = :s"),
                      {"s": slug}).one_or_none()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Register regions the API can run.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add", help="add or update a region from its data folder").add_argument("folder", type=Path)
    commands.add_parser("list", help="show the registered regions")
    args = parser.parse_args(argv)

    if args.command == "add":
        try:
            region = add(args.folder)
        except (OSError, ValueError, KeyError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"Region {region['slug']} ready; closed edges: {', '.join(region['closed_edges'])}")
    else:
        with get_engine().connect() as db:
            for slug, name, level in db.execute(text("SELECT slug, name, data_level FROM regions ORDER BY slug")):
                print(f"{slug}  {level}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
