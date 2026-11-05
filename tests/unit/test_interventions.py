"""The intervention catalog and the traffic-light arithmetic, without SUMO."""

import re
from pathlib import Path

import pytest

from simulation.interventions import CATALOG_FILE, InterventionError, load_catalog, split_green

CATALOG = Path(__file__).resolve().parents[2] / "data" / "regions" / "meden-rudnik" / CATALOG_FILE

# netconvert's default program for the new light at Петко Росен / Георги
# Попаянов (junction 288273131); links 8-10 come from Петко Росен.
DEFAULT_STATES = ["GGGgGGggrrr", "Gyyyyyyyrrr", "GrrrrrrrGGg", "Grrrrrrryyy"]
DEFAULT_DURATIONS = [42, 3, 42, 3]
PETKO_ROSEN = {8, 9, 10}


def test_catalog_has_the_four_core_items_of_d2():
    catalog = load_catalog(CATALOG)
    assert set(catalog.items) == {"C1a", "C1b", "C2", "C3", "C4"}
    for code, item in catalog.items.items():
        # The shape the comparison contract expects for scenario C.
        assert re.fullmatch(r"[A-Z][0-9]+", item.id)
        assert item.variant is None or re.fullmatch(r"[a-z]", item.variant)
        assert item.code == code
        assert re.search("[а-я]", item.label), "UI labels are in Bulgarian"
    assert catalog.items["C1a"].params["favoured_green_share"] == 0.5
    assert catalog.items["C1b"].params["favoured_green_share"] == 0.35
    # Only C3 and C4 change which way drivers go (decision 0002).
    assert {c for c, i in catalog.items.items() if i.changes_routes} == {"C3", "C4"}


def test_catalog_refuses_unknown_and_excluded_combinations():
    catalog = load_catalog(CATALOG)
    assert [i.code for i in catalog.pick(["C1a", "C4"])] == ["C1a", "C4"]
    with pytest.raises(InterventionError, match="not in the catalog"):
        catalog.pick(["C9"])
    with pytest.raises(InterventionError, match="not combined"):
        catalog.pick(["C2", "C3"])
    with pytest.raises(InterventionError, match="not combined"):
        catalog.pick(["C2", "C4"])
    with pytest.raises(InterventionError, match="picked twice"):
        catalog.pick(["C1a", "C1b"])


def test_green_split_keeps_the_cycle_and_the_yellow_phases():
    c1b = split_green(DEFAULT_STATES, DEFAULT_DURATIONS, PETKO_ROSEN, 90, 0.35)
    assert c1b == [55, 3, 29, 3]  # 84 s of green, round(84 * 0.35) = 29 for Петко Росен
    c1a = split_green(DEFAULT_STATES, DEFAULT_DURATIONS, PETKO_ROSEN, 90, 0.5)
    assert c1a == [42, 3, 42, 3]


def test_green_split_divides_a_group_by_the_default_durations():
    states = ["GGrr", "yyrr", "rrGr", "rrGG", "rryy"]
    # Links 2-3 are favoured; their two phases share 30 s in the ratio 10:20.
    assert split_green(states, [30, 3, 10, 20, 3], {2, 3}, 66, 0.5) == [30, 3, 10, 20, 3]
    assert split_green(states, [30, 3, 10, 20, 3], {2, 3}, 66, 0.25) == [45, 3, 5, 10, 3]


def test_green_split_needs_green_for_both_sides():
    with pytest.raises(InterventionError, match="green phases both"):
        split_green(["GGGG", "yyyy"], [40, 3], {0}, 90, 0.5)
    with pytest.raises(InterventionError, match="no green time"):
        split_green(DEFAULT_STATES, DEFAULT_DURATIONS, PETKO_ROSEN, 6, 0.5)
