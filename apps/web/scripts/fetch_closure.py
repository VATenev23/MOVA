"""Download the closed street section (decision D1) from OpenStreetMap as GeoJSON.

Usage, from the repository root:
    python apps/web/scripts/fetch_closure.py

One small request to the OSM API for one way and its nodes. The output is map
data © OpenStreetMap contributors, ODbL 1.0; the source and date are stored in
the file. Until the API serves the network, the web app draws the closure from it.
"""

import json
import math
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# Петрова нива between Константин Петканов and Георги Попаянов, from
# data/regions/meden-rudnik/region.json (PR #43).
OSM_WAY = 332219043
URL = f"https://api.openstreetmap.org/api/0.6/way/{OSM_WAY}/full.json"
USER_AGENT = "MOVA student project (github.com/VATenev23/try-the-city)"
OUT = Path(__file__).resolve().parents[1] / "public" / "regions" / "meden-rudnik" / "closure.geojson"


def length_m(coords: list[list[float]]) -> float:
    """Great-circle length of a lon/lat polyline."""
    total = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(coords, coords[1:]):
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp, dl = p2 - p1, math.radians(lon2 - lon1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        total += 2 * 6_371_000 * math.asin(math.sqrt(a))
    return total


def main() -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        elements = json.load(response)["elements"]

    nodes = {e["id"]: (e["lon"], e["lat"]) for e in elements if e["type"] == "node"}
    way = next(e for e in elements if e["type"] == "way" and e["id"] == OSM_WAY)
    # Node order is the way's direction, which for a one-way street is the driving direction.
    coords = [[round(nodes[n][0], 7), round(nodes[n][1], 7)] for n in way["nodes"]]

    feature = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coords},
        "properties": {
            "name": way["tags"].get("name"),
            "osm_way": OSM_WAY,
            "oneway": way["tags"].get("oneway") == "yes",
            "lanes": int(way["tags"]["lanes"]) if "lanes" in way["tags"] else None,
            "length_m": round(length_m(coords)),
            "source": URL,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "license": "© OpenStreetMap contributors, ODbL 1.0",
        },
    }
    collection = {"type": "FeatureCollection", "features": [feature]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(collection, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    # Relative path: a Windows console may not be able to print a Cyrillic folder name.
    print(f"wrote apps/web/public/regions/meden-rudnik/{OUT.name}: "
          f"{len(coords)} points, {feature['properties']['length_m']} m")


if __name__ == "__main__":
    main()
