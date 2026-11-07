"""job.run on the toy fixture, without the API: traffic levels and the access rule."""

import shutil
from pathlib import Path

import pytest

from mova_worker.job import run

from conftest import SUMO

FIXTURE = Path(__file__).resolve().parents[3] / "data" / "fixtures" / "two-routes"

pytestmark = pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")


@pytest.fixture
def inputs(tmp_path):
    folder = tmp_path / "job" / "inputs"
    folder.mkdir(parents=True)
    for f in ("network.nod.xml", "network.edg.xml", "trips.xml"):
        shutil.copyfile(FIXTURE / f, folder / f)
    SUMO.run("netconvert", ["--node-files", "network.nod.xml", "--edge-files", "network.edg.xml",
                            "--output-file", "base.net.xml"], cwd=folder)
    return {"net": folder / "base.net.xml", "trips": folder / "trips.xml"}


def job(scenario: dict, **settings) -> dict:
    return {"job_id": "j1", "attempt_id": "a1",
            "params": {"region": "two-routes", "scenario": scenario, "settings": {"end_s": 1800, **settings}}}


def test_a_traffic_level_scales_the_trips_for_this_job(inputs, tmp_path):
    result, _ = run(job({"key": "A"}, demand_level=0.8), inputs, tmp_path / "job" / "run", SUMO)
    assert result["demand_level"] == 0.8
    assert result["scenario"]["groups"]["all"]["expected"] == 176  # round(220 * 0.8)
    assert "trips_080.xml" in result["input_hashes"]


def test_without_a_level_the_trips_are_unchanged(inputs, tmp_path):
    result, _ = run(job({"key": "A"}), inputs, tmp_path / "job" / "run", SUMO)
    assert result["demand_level"] == 1.0
    assert result["scenario"]["groups"]["all"]["expected"] == 220
