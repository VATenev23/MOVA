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
