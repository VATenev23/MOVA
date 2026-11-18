"""Rule 4 with real netconvert networks: a deleted turn that cuts trips off is caught."""

import shutil
from pathlib import Path

import pytest
import sumolib

from simulation.access import AccessCutError, check_access, cut_pairs
from simulation.sumo import Sumo, SumoNotFoundError

FIXTURE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "two-routes"

try:
    SUMO = Sumo.find()
except SumoNotFoundError:
    SUMO = None

pytestmark = pytest.mark.skipif(SUMO is None, reason="SUMO is not installed")


def build(tmp_path: Path, name: str, deleted_turn: tuple[str, str] | None = None) -> sumolib.net.Net:
    for f in ("network.nod.xml", "network.edg.xml"):
        shutil.copyfile(FIXTURE / f, tmp_path / f)
    args = ["--node-files", "network.nod.xml", "--edge-files", "network.edg.xml", "--output-file", name]
    if deleted_turn:
        (tmp_path / "ban.con.xml").write_text(
            f'<connections><delete from="{deleted_turn[0]}" to="{deleted_turn[1]}"/></connections>',
            encoding="utf-8",
        )
        args += ["--connection-files", "ban.con.xml"]
    SUMO.run("netconvert", args, cwd=tmp_path)
    return sumolib.net.readNet(str(tmp_path / name), withConnections=True)


def test_a_turn_ban_that_cuts_off_the_spur_is_caught(tmp_path):
    before = build(tmp_path, "before.net.xml")
    after = build(tmp_path, "after.net.xml", deleted_turn=("main_a", "spur"))
    cuts = cut_pairs(before, after, FIXTURE / "trips.xml")
    assert [(c.origin, c.destination, c.trips) for c in cuts] == [("in", "spur", 20)]
    with pytest.raises(AccessCutError, match="20 trips"):
        check_access(before, after, FIXTURE / "trips.xml")


def test_a_turn_ban_with_a_detour_cuts_no_one(tmp_path):
    before = build(tmp_path, "before.net.xml")
    after = build(tmp_path, "after.net.xml", deleted_turn=("main_a", "main_b"))
    # in -> out still has the detour; in -> spur never used main_a -> main_b.
    assert cut_pairs(before, after, FIXTURE / "trips.xml") == []
