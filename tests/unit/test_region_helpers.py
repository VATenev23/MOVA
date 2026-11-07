"""Small pieces of the region runner that don't need SUMO or OpenStreetMap."""

import pytest

from simulation.outputs import read_expected_trips
from simulation.pipeline import NetworkSource
from simulation.region import _round_preserving_total


def test_rounding_keeps_the_total():
    counts = _round_preserving_total({"a": 1.4, "b": 1.4, "c": 1.2})
    assert sum(counts.values()) == 4  # round(4.0), not 1 + 1 + 1
    assert counts == {"a": 2, "b": 1, "c": 1}


def test_rounding_drops_pairs_with_no_trips():
    assert _round_preserving_total({"a": 0.2, "b": 0.9}) == {"b": 1}


def test_group_comes_from_param_when_present(tmp_path):
    trips = tmp_path / "trips.xml"
    trips.write_text(
        '<routes>'
        '<trip id="t1" depart="0" from="e1" to="e2"><param key="group" value="inside->N"/></trip>'
        '<trip id="t2" depart="1" from="e1" to="e2"/>'
        '</routes>',
        encoding="utf-8",
    )
    groups = {t.id: t.group for t in read_expected_trips(trips)}
    assert groups == {"t1": "inside->N", "t2": "e1->e2"}


def test_network_source_needs_exactly_one_kind_of_network(tmp_path):
    with pytest.raises(ValueError):
        NetworkSource(trips=tmp_path / "t.xml")
    with pytest.raises(ValueError):
        NetworkSource(trips=tmp_path / "t.xml", net=tmp_path / "n.net.xml",
                      nodes=tmp_path / "a.nod.xml", edges=tmp_path / "a.edg.xml")
    source = NetworkSource(trips=tmp_path / "t.xml", net=tmp_path / "n.net.xml")
    assert source.netconvert_inputs() == ["--sumo-net-file", "n.net.xml"]


def test_closing_an_edge_that_is_not_in_the_network_is_refused(tmp_path):
    # netconvert ignores unknown ids in --remove-edges.explicit, so without this
    # check a typo would run a "closed" scenario with nothing closed.
    from pathlib import Path

    from simulation.pipeline import Scenario, ScenarioError, SimulationSettings, run_scenario

    fixture = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "two-routes"
    source = NetworkSource.from_dir(fixture)
    assert "main_a" in source.edge_ids()
    with pytest.raises(ScenarioError, match="main_aa"):
        run_scenario(None, source, Scenario("B", "typo", ("main_aa",)), SimulationSettings(), tmp_path)
