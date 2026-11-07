"""Meden Rudnik A, B and C through the API and the worker: the same numbers as the command line.

Needs the generated network from `python -m simulation.region` (raw/ and
generated/ are not committed), so CI skips it.
"""

import json

import pytest
import sumolib

from conftest import REPO, needs_api
from mova_worker.cli import main as worker_main
from simulation.netlookup import edges_of_way

REGION = REPO / "data" / "regions" / "meden-rudnik"
FIXTURE = REGION / "fixtures" / "comparison.v1.json"

pytestmark = [
    *needs_api,
    pytest.mark.skipif(not (REGION / "generated" / "trips.xml").exists(), reason="region not built locally"),
]


def test_worker_reproduces_the_committed_meden_rudnik_result(api, monkeypatch, tmp_path):
    api.reset()
    region = json.loads((REGION / "region.json").read_text(encoding="utf-8"))
    net = REGION / "generated" / "base.net.xml"
    closed = edges_of_way(sumolib.net.readNet(str(net)), region["closure"]["osm_way"])
    experiment, (job_a, job_b, job_c) = api.enqueue(
        [
            {"key": "A", "label": "baseline"},
            {"key": "B", "label": "Петрова нива closed", "closed_edges": closed},
            {"key": "C", "label": "Петрова нива closed + C2", "closed_edges": closed, "interventions": ["C2"]},
        ],
        {"net": net, "trips": REGION / "generated" / "trips.xml", "catalog": REGION / "interventions.json"},
        {"end_s": region["simulation"]["end_s"], "seed": region["simulation"]["seed"]},
    )
    monkeypatch.setenv("MOVA_WORKER_TOKEN", api.worker_token())
    assert worker_main(["--api", api.url, "--until-empty", "--work-dir", str(tmp_path)]) == 0
    assert api.experiment_status(experiment) == "succeeded"

    committed = {s["key"]: s for s in json.loads(FIXTURE.read_text(encoding="utf-8"))["scenarios"]}
    for key, job_id in (("A", job_a), ("B", job_b)):
        scenario = api.job(job_id).result["scenario"]
        assert scenario["groups"] == committed[key]["groups"], key  # every group, every number
        assert scenario["quality"] == committed[key]["quality"]

    c = api.job(job_c).result
    assert c["scenario"]["groups"]["all"]["expected"] == committed["A"]["groups"]["all"]["expected"]
    assert [i["id"] for i in c["scenario"]["interventions"]] == ["C2"]
    assert {row["intervention"] for row in c["intervention_table"]} == {"C2"}
