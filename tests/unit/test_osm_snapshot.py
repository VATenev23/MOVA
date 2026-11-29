"""The pinned OSM snapshot (#97), without the network."""

from simulation.region import _with_bounds, overpass_query

BOX = {"south": 42.437, "west": 27.396, "north": 42.477, "east": 27.436}


def test_the_query_asks_for_the_map_as_it_was_at_the_snapshot():
    q = overpass_query(BOX, "2026-11-05T07:42:49Z")
    assert q.startswith('[out:xml][timeout:180][date:"2026-11-05T07:42:49Z"];')
    assert "node(42.437,27.396,42.477,27.436)" in q  # Overpass wants south,west,north,east
    assert q.rstrip().endswith("out meta;")


def test_bounds_are_added_like_the_osm_api_returns_them():
    overpass = (b'<?xml version="1.0" encoding="UTF-8"?>\n<osm version="0.6" generator="Overpass API">\n'
                b'<note>x</note>\n<node id="1" lat="42.45" lon="27.41"/>\n</osm>\n')
    out = _with_bounds(overpass, BOX)
    assert b'<bounds minlat="42.4370000" minlon="27.3960000" maxlat="42.4770000" maxlon="27.4360000"/>' in out
    assert out.index(b"<bounds") < out.index(b"<node")
    assert _with_bounds(out, BOX) == out  # never added twice
