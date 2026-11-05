"""Runs real SUMO on the two-routes fixture (brief §19: baseline, detour, fully cut route)."""

import json
import os
import shutil
from pathlib import Path

import pytest

from simulation.accounting import ALL_GROUPS
from simulation.contract import CONTRACT_FILE, SCHEMA_FILE, rule_problems
from simulation.stage0 import run_stage0
from simulation.sumo import Sumo, SumoNotFoundError

FIXTURE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "two-routes"

try:
    SUMO = Sumo.find()
except SumoNotFoundError:
    # CI sets REQUIRE_SUMO so a broken install fails loudly instead of skipping.
    if os.environ.get("REQUIRE_SUMO"):
        raise
    SUMO = None

pytestmark = pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")


@pytest.fixture(scope="module")
def stage0(tmp_path_factory):
    return run_stage0(FIXTURE, tmp_path_factory.mktemp("runs"), sumo=SUMO)


def test_baseline_completes_every_trip(stage0):
    _, results, _ = stage0
    a = results["A"]
    assert a.quality_passed, a.quality_reasons
    m = a.metrics[ALL_GROUPS]
    assert m.expected == m.arrived == 220


def test_closure_reroutes_through_trips_and_cuts_the_spur(stage0):
    _, results, comparison = stage0
    a, b = results["A"], results["B"]

    through_a, through_b = a.metrics["in->out"], b.metrics["in->out"]
    assert through_b.arrived == through_b.expected == 200  # detour exists
    assert through_b.mean_time > through_a.mean_time  # and it is slower

    spur_b = b.metrics["in->spur"]
    assert spur_b.unroutable == spur_b.expected == 20  # counted, not dropped
    assert not b.quality_passed

    for result in (a, b):
        m = result.metrics[ALL_GROUPS]
        assert m.arrived + m.running + m.not_departed + m.unroutable + m.missing == 220

    assert comparison["groups"]["in->spur"]["completion_rate_change"] == -1.0


def test_run_writes_manifest_and_results(stage0):
    run_dir, _, _ = stage0
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["data_level"] == "synthetic fixture"
    assert manifest["engine_version"].startswith("Eclipse SUMO")
    assert set(manifest["input_hashes"]) == {"network.nod.xml", "network.edg.xml", "trips.xml"}
    for key in ("A", "B"):
        assert (run_dir / key / "result.json").exists()
        assert (run_dir / key / "trips.csv").exists()


def test_run_writes_the_comparison_contract(stage0):
    jsonschema = pytest.importorskip("jsonschema")
    run_dir, _, _ = stage0
    document = json.loads((run_dir / CONTRACT_FILE).read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    jsonschema.validate(document, schema, format_checker=jsonschema.FormatChecker())
    assert rule_problems(document) == []
    b = document["scenarios"][1]
    assert b["quality"]["reasons"] == [{"code": "unroutable", "count": 20}]
    assert "streets" not in document  # the toy network has no map projection


def test_works_from_a_folder_with_non_latin_characters(stage0, tmp_path):
    # SUMO on Windows opens files through the system ANSI code page, so a path
    # like "Джон Атанасов 26-27" breaks on a Western-locale PC (Iveta's laptop)
    # but works on a Bulgarian one. "é" and "路" are outside both code pages,
    # so this fails on any Windows locale if absolute paths reach SUMO.
    project = tmp_path / "Джон Атанасов 26-27 é 路"
    fixture = project / "two-routes"
    shutil.copytree(FIXTURE, fixture)
    _, results, _ = run_stage0(fixture, project / "runs", sumo=SUMO)
    _, reference, _ = stage0
    for key in ("A", "B"):
        assert results[key].metrics == reference[key].metrics


def test_same_inputs_give_same_metrics(stage0, tmp_path):
    _, first, _ = stage0
    _, second, _ = run_stage0(FIXTURE, tmp_path, sumo=SUMO)
    for key in ("A", "B"):
        assert first[key].metrics == second[key].metrics
