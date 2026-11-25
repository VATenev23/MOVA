"""The API's comparison rules against the command line's (no database needed).

comparison.py repeats a few lines of simulation.accounting and
simulation.contract, because the API doesn't install the simulation
package. These tests make sure the copies give the same numbers as the
committed Meden Rudnik fixture, which the command line wrote.
"""

import copy
import json
from pathlib import Path

import pytest

from mova_api import comparison, regions

REPO = Path(__file__).resolve().parents[3]
REGION = REPO / "data" / "regions" / "meden-rudnik"
FIXTURE = json.loads((REGION / "fixtures" / "comparison.v1.json").read_text(encoding="utf-8"))
CATALOG = json.loads((REGION / "interventions.json").read_text(encoding="utf-8"))


def test_group_changes_match_the_command_line():
    scenarios = {s["key"]: s for s in FIXTURE["scenarios"]}
    for expected in FIXTURE["comparisons"]:
        base, variant = expected["base"], expected["variant"]
        got = comparison.compare_groups(scenarios[base]["groups"], scenarios[variant]["groups"], base, variant)
        assert got == expected["groups"]


def test_the_fixture_passes_the_rules():
    assert comparison.rule_problems(FIXTURE["scenarios"]) == []


def test_trips_that_dont_add_up_are_a_problem():
    scenarios = copy.deepcopy(FIXTURE["scenarios"])
    scenarios[1]["groups"]["all"]["arrived"] -= 1  # one trip silently gone
    assert any("trips counted" in p for p in comparison.rule_problems(scenarios))


def test_different_demand_is_a_problem():
    scenarios = copy.deepcopy(FIXTURE["scenarios"])
    for m in (scenarios[1]["groups"]["all"],):
        m["expected"] += 1
        m["missing"] += 1
    assert any("different trip demand" in p for p in comparison.rule_problems(scenarios))


def test_c_is_compared_with_b_too():
    assert comparison.comparisons_to_make(["A", "B", "C"]) == [("A", "B"), ("A", "C"), ("B", "C")]
    assert comparison.comparisons_to_make(["A", "B"]) == [("A", "B")]


@pytest.mark.parametrize("codes", [[], ["C1a"], ["C2"], ["C3", "C1b"], ["C4", "C1a"]])
def test_catalog_allows_single_items_and_agreed_pairs(codes):
    assert sorted(regions.check_choice(CATALOG, codes)) == sorted(codes)


def test_pairs_come_back_in_catalog_order():
    assert regions.check_choice(CATALOG, ["C3", "C1b"]) == ["C1b", "C3"]


@pytest.mark.parametrize("codes, says", [
    (["C9"], "няма такава намеса"),
    (["C2", "C4"], "C2 дава предимство"),  # excluded on Nov 5, with its reason
    (["C2", "C3"], "не е разрешена двойка"),
    (["C1a", "C1b"], "не е разрешена двойка"),
    (["C3", "C3"], "два пъти"),
    (["C1a", "C3", "C4"], "една разрешена двойка"),
])
def test_catalog_refuses_other_choices(codes, says):
    with pytest.raises(regions.CatalogError, match=says):
        regions.check_choice(CATALOG, codes)


def test_every_catalog_code_is_listed():
    assert list(regions.catalog_codes(CATALOG)) == ["C1a", "C1b", "C2", "C3", "C4"]


def test_closed_edges_follow_the_netconvert_names():
    edges = ["332219043#0", "332219043#1", "-332219043", "3322190430", "26312606"]
    assert regions.edges_of_way(edges, 332219043) == ["-332219043", "332219043#0", "332219043#1"]
    with pytest.raises(ValueError):
        regions.edges_of_way(edges, 1)


@pytest.mark.skipif(not (REGION / "generated" / "base.net.xml").exists(), reason="region not built locally")
def test_region_matches_the_command_line(tmp_path, monkeypatch):
    """Registering Meden Rudnik finds the same closed edges and street lines as the fixture."""
    from mova_api.config import get_settings

    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        row, config = regions.region_config(REGION)
        b = next(s for s in FIXTURE["scenarios"] if s["key"] == "B")
        assert config["closure"]["closed_edges"] == b["closed_edges"]
        assert row["data_level"] == FIXTURE["data_level"]
        streets = json.loads((tmp_path / "inputs" / config["streets_sha256"]).read_text(encoding="utf-8"))
        assert [f["geometry"] for f in streets["features"]] == [f["geometry"] for f in FIXTURE["streets"]["features"]]
        assert {i["role"] for i in config["inputs"]} == {"net", "trips", "catalog"}
    finally:
        get_settings.cache_clear()


def test_a_time_profile_that_doesnt_add_up_is_a_problem():
    scenarios = copy.deepcopy(FIXTURE["scenarios"])
    assert comparison.rule_problems(scenarios) == []  # the fixture's own profile adds up
    scenarios[1]["time_profile"][0]["arrived"] -= 1
    assert comparison.rule_problems(scenarios) == ["B: time_profile arrived doesn't add up to the arrived trips"]
    scenarios[1]["time_profile"][0]["departing"] += 1
    assert "B: time_profile departing doesn't add up to the expected trips" in comparison.rule_problems(scenarios)
