"""The D2 catalog on the real Meden Rudnik network (brief §16, Stage 0B + C).

Needs the OSM extract in data/regions/meden-rudnik/raw/ (not committed:
`python -m simulation.region` downloads it), so CI skips this file. The runs
cover all four kinds of intervention.
"""

import json
import os
from pathlib import Path

import jsonschema
import pytest
import sumolib

from simulation.accounting import ALL_GROUPS
from simulation.contract import CONTRACT_FILE, SCHEMA_FILE, rule_problems
from simulation.interventions import CATALOG_FILE, InterventionError, load_catalog, resolve
from simulation.region import run_region
from simulation.sumo import Sumo, SumoNotFoundError

REGION = Path(__file__).resolve().parents[2] / "data" / "regions" / "meden-rudnik"

try:
    SUMO = Sumo.find()
except SumoNotFoundError:
    if os.environ.get("REQUIRE_SUMO"):
        raise
    SUMO = None

pytestmark = [
    pytest.mark.skipif(SUMO is None, reason="SUMO is not installed"),
    pytest.mark.skipif(not (REGION / "raw" / "osm.xml").exists(), reason="OSM extract not downloaded"),
]


@pytest.mark.parametrize("codes", [["C1b", "C3"], ["C1a", "C4"], ["C2"]])
def test_catalog_pair_applies_and_every_trip_is_counted(codes, tmp_path):
    run_dir, results, _, _, _, comparison_c = run_region(REGION, tmp_path, sumo=SUMO, intervention_codes=codes)

    a, c = results["A"].metrics[ALL_GROUPS], results["C"].metrics[ALL_GROUPS]
    assert c.expected == a.expected  # the identical trip demand for A, B and C
    assert c.arrived + c.running + c.not_departed + c.unroutable + c.missing == c.expected
    assert comparison_c["base"] == "B" and comparison_c["variant"] == "C"

    assert [i.code for i in results["C"].scenario.interventions] == codes
    assert {row["intervention"] for row in results["C"].patch.table} == set(codes)

    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    items = manifest["interventions"]["C"]["contract_items"]
    assert [i["id"] + (i["variant"] or "") for i in items] == codes
    for item in items:
        lon, lat = item["point"]
        assert 27.41 < lon < 27.43 and 42.45 < lat < 42.47  # inside the study area
        assert item["edge_ids"]

    # Until the scenario C contract lands, the web app's file stays A and B.
    document = json.loads((run_dir / CONTRACT_FILE).read_text(encoding="utf-8"))
    assert [s["key"] for s in document["scenarios"]] == ["A", "B"]
    jsonschema.validate(document, json.loads(SCHEMA_FILE.read_text(encoding="utf-8")))
    assert rule_problems(document) == []


def test_c2_and_c4_contradict_each_other(tmp_path):
    # C2's path starts with the left turn that C4 bans. The catalog excludes
    # the pair; without that, the patch check still stops the run.
    with pytest.raises(InterventionError, match="C2 \\+ C4 are not combined"):
        run_region(REGION, tmp_path, sumo=SUMO, intervention_codes=["C2", "C4"])
    catalog = load_catalog(REGION / CATALOG_FILE)
    closed = sumolib.net.readNet(str(REGION / "generated" / "base.net.xml"), withConnections=True)
    with pytest.raises(InterventionError, match="C2 \\+ C4 contradict each other"):
        resolve(closed, (catalog.items["C2"], catalog.items["C4"]))
