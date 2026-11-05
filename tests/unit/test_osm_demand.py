"""The assumed demand on a tiny hand-made OSM map where the answer is known.

One east-west road n1 - n2 - n3 - n4 - n5; the centre is far to the east.
The study area covers n3 only, and n2 / n4 are its boundary nodes (where the
clipped SUMO network would end).
"""

import pytest

from simulation.osm_demand import BBox, read_osm, study_area_flows

LAT = 42.0
DLAT_20M = 20 / 111_000
DLON_20M = 20 / 82_490  # metres per degree of longitude at 42°N


def square(way_id, lat, lon, tags, size=1.0):
    """A square building ~20 m x 20 m x size, as an OSM way plus its 4 nodes."""
    corners = [(0, 0), (0, 1), (1, 1), (1, 0)]
    nodes = "".join(
        f'<node id="{way_id}{i}" lat="{lat + dy * DLAT_20M * size}" lon="{lon + dx * DLON_20M * size}"/>'
        for i, (dy, dx) in enumerate(corners)
    )
    refs = "".join(f'<nd ref="{way_id}{i}"/>' for i in (*range(4), 0))
    tag_xml = "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
    return nodes + f'<way id="{way_id}">{refs}{tag_xml}</way>'


OSM = f"""<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <bounds minlat="41.99" minlon="26.999" maxlat="42.01" maxlon="27.011"/>
  <node id="n1" lat="{LAT}" lon="27.0000"/>
  <node id="n2" lat="{LAT}" lon="27.0025"/>
  <node id="n3" lat="{LAT}" lon="27.0050"/>
  <node id="n4" lat="{LAT}" lon="27.0075"/>
  <node id="n5" lat="{LAT}" lon="27.0105"/>
  <way id="1">
    <nd ref="n1"/><nd ref="n2"/><nd ref="n3"/><nd ref="n4"/><nd ref="n5"/>
    <tag k="highway" v="residential"/>
  </way>
  {square(10, LAT + 0.0003, 27.005, {"building": "apartments", "building:levels": "5"})}
  {square(20, LAT + 0.0003, 27.0005, {"building": "house"}, size=0.5)}
  {square(30, LAT + 0.0003, 27.0102, {"building": "house"}, size=0.5)}
  {square(40, LAT + 0.0003, 27.0050, {"building": "yes"}, size=0.25)}
</osm>
"""
STUDY = BBox(south=41.999, west=27.004, north=42.001, east=27.006)
CENTRE = (42.0, 27.05)


@pytest.fixture
def osm(tmp_path):
    path = tmp_path / "map.osm"
    path.write_text(OSM, encoding="utf-8")
    return read_osm(path)


def test_homes_from_footprint_and_floors(osm):
    _, buildings, _ = osm
    homes = sorted(b.homes for b in buildings)
    # 400 m2 x 5 floors / 70 = 28.6; two 100 m2 houses x 2 floors / 70 = 2.9.
    # The 25 m2 untagged building is a shed: ignored.
    assert homes == pytest.approx([2.86, 2.86, 28.6], rel=0.01)


def test_flows_follow_routes_to_the_centre(osm):
    graph, buildings, extract = osm
    summary = study_area_flows(graph, buildings, extract, STUDY, {"n2", "n4"}, CENTRE)
    flows = {(f.origin_node, f.destination_node): f for f in summary.flows}

    inside = flows[(None, "n4")]  # starts inside, leaves east toward the centre
    assert inside.origin_point is not None
    assert inside.homes == pytest.approx(28.6, abs=0.1)

    through = flows[("n2", "n4")]  # from the west house, straight through the area
    assert through.origin_point is None
    assert through.homes == pytest.approx(2.9, abs=0.1)

    # The east house never touches the area, but it is still counted.
    assert summary.homes_outside_routes == pytest.approx(2.9, abs=0.1)
    assert summary.homes_unrouted == 0


def test_every_home_is_accounted_for(osm):
    graph, buildings, extract = osm
    summary = study_area_flows(graph, buildings, extract, STUDY, {"n2", "n4"}, CENTRE)
    accounted = sum(f.homes for f in summary.flows) + summary.homes_outside_routes + summary.homes_unrouted
    assert accounted == pytest.approx(summary.homes_total)


def test_a_route_that_only_passes_a_boundary_node_is_not_through_traffic(osm):
    graph, buildings, extract = osm
    # Pretend n3 is a boundary node too: the west house's route then meets
    # n2 and n3 with nothing inside the area between them.
    study = BBox(south=41.999, west=27.0055, north=42.001, east=27.006)
    summary = study_area_flows(graph, buildings, extract, study, {"n2", "n3", "n4"}, CENTRE)
    assert ("n2", "n3") not in {(f.origin_node, f.destination_node) for f in summary.flows}
