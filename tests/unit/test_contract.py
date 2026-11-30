"""Every committed comparison file follows the contract (packages/contracts)."""

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from simulation.contract import SCHEMA_FILE, rule_problems

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
COMMITTED = sorted(
    [*ROOT.glob("packages/contracts/examples/comparison.*.json"), *ROOT.glob("data/regions/*/fixtures/*.json")]
)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(document: dict) -> None:
    jsonschema.validate(document, SCHEMA, format_checker=jsonschema.FormatChecker())


@pytest.mark.parametrize("path", COMMITTED, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_committed_comparison_files_follow_the_contract(path):
    document = load(path)
    validate(document)
    assert rule_problems(document) == []


def test_there_is_a_real_network_fixture():
    assert any(load(p)["data_level"] == "working_model" for p in COMMITTED)


@pytest.fixture
def example():
    return load(ROOT / "packages/contracts/examples/comparison.stage0.json")


def test_counts_that_dont_add_up_are_caught(example):
    broken = copy.deepcopy(example)
    broken["scenarios"][0]["groups"]["all"]["arrived"] -= 1
    assert any("counted" in p for p in rule_problems(broken))


def test_different_demand_in_a_and_b_is_caught(example):
    broken = copy.deepcopy(example)
    broken["scenarios"][1]["groups"]["all"]["expected"] += 1
    broken["scenarios"][1]["groups"]["all"]["missing"] += 1  # keep its own counts consistent
    assert any("different trip demand" in p for p in rule_problems(broken))


def test_passed_with_reasons_is_caught(example):
    broken = copy.deepcopy(example)
    broken["scenarios"][1]["quality"]["passed"] = True
    assert any("quality.passed" in p for p in rule_problems(broken))


# Buses (decision 0005): an optional block, so every older file stays valid.

@pytest.fixture
def with_buses():
    return load(ROOT / "packages/contracts/examples/comparison.transit.example.json")


def test_the_bus_example_is_labelled_as_made_up(with_buses):
    assert with_buses["data_level"] == "synthetic_fixture"
    assert all("ПРИМЕР" in s["transit"]["source"]["label"] for s in with_buses["scenarios"])


def test_bus_counts_that_dont_add_up_are_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    broken["scenarios"][0]["transit"]["lines"][0]["buses"]["arrived"] -= 1
    assert any("buses counted" in p for p in rule_problems(broken))


def test_a_missed_stop_count_that_doesnt_match_the_stops_is_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    broken["scenarios"][1]["transit"]["lines"][3]["missed_stops"] = 0
    assert any("missed_stops" in p for p in rule_problems(broken))


def test_different_buses_in_a_and_b_are_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    buses = broken["scenarios"][1]["transit"]["lines"][0]["buses"]
    buses["expected"] += 1
    buses["missing"] += 1  # keep its own counts consistent
    assert any("different buses" in p for p in rule_problems(broken))


def test_buses_in_only_one_scenario_are_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    del broken["scenarios"][1]["transit"]
    problems = rule_problems(broken)
    assert any("every scenario or in none" in p for p in problems)
    assert any("exactly when both scenarios have buses" in p for p in problems)


def test_a_bus_change_without_buses_is_caught(example):
    broken = copy.deepcopy(example)
    broken["comparisons"][0]["transit"] = {}
    assert any("exactly when both scenarios have buses" in p for p in rule_problems(broken))


def test_a_line_with_no_arrivals_uses_null_times(with_buses):
    # No arrivals: null, never 0 (AGENTS.md).
    doc = copy.deepcopy(with_buses)
    line = doc["scenarios"][1]["transit"]["lines"][0]
    line["buses"].update(arrived=0, running=4)
    line["mean_time_s"] = line["p90_time_s"] = None
    doc["comparisons"][0]["transit"][line["id"]].update(
        mean_time_change_s=None, p90_time_change_s=None, same_buses_completed=False)
    validate(doc)
    assert rule_problems(doc) == []


def test_a_bus_change_missing_a_line_is_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    broken["comparisons"][0]["transit"].pop("9:centre")
    assert any("one entry per bus line" in p for p in rule_problems(broken))


def test_repeated_line_ids_are_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    lines = broken["scenarios"][1]["transit"]["lines"]
    lines.append(copy.deepcopy(lines[0]))
    assert any("line ids repeat" in p for p in rule_problems(broken))


def test_a_stop_missing_from_the_map_is_caught(with_buses):
    broken = copy.deepcopy(with_buses)
    broken["scenarios"][0]["transit"]["stops_geojson"]["features"].pop(0)
    assert any("missing from stops_geojson" in p for p in rule_problems(broken))
