"""Committed "Find variants" results follow packages/contracts/variants.schema.json."""

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from simulation.find_variants import VARIANTS_SCHEMA, variant_problems

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(VARIANTS_SCHEMA.read_text(encoding="utf-8"))
EXAMPLES = sorted(ROOT.glob("packages/contracts/examples/variants.*.json"))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_schema_itself_is_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_there_is_an_example():
    assert EXAMPLES


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_examples_follow_the_contract(path):
    document = load(path)
    jsonschema.validate(document, SCHEMA, format_checker=jsonschema.FormatChecker())
    assert variant_problems(document) == []


@pytest.fixture
def example():
    return load(EXAMPLES[0])


def test_an_invalid_candidate_with_scores_is_caught(example):
    broken = copy.deepcopy(example)
    invalid = next(v for v in broken["stage1"] if not v["valid"])
    invalid["mean_change_s"] = -50.0
    assert any("invalid but has scores" in p for p in variant_problems(broken))


def test_a_finalist_that_was_dominated_is_caught(example):
    broken = copy.deepcopy(example)
    dominated = next(v for v in broken["stage1"] if v["valid"] and v["dominated_by"])
    broken["finalists"].append({**dominated, "labels": ["x"], "confirmed": True, "rerun_failures": []})
    assert any("not a valid, non-dominated" in p for p in variant_problems(broken))


def test_a_measured_data_level_is_refused(example):
    broken = copy.deepcopy(example)
    broken["data_level"] = "measured"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(broken, SCHEMA)
