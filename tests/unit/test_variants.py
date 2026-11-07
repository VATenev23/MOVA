"""Find variants on small hand-calculated examples (issue #25).

The point of these tests: an invalid or incomplete candidate can never be
recommended, and the choice follows the rules in variants.py exactly.
"""

import json
import xml.etree.ElementTree as ET

import pytest

from simulation.interventions import load_catalog
from simulation.variants import (
    Candidate,
    RunSummary,
    candidates,
    confirm,
    finalists,
    judge,
    scale_trips,
)

CATALOG = {
    "items": [
        {"id": "C1", "label": "light", "kind": "traffic_light", "changes_routes": False,
         "node": "1", "variants": {"a": {"label": "light a"}, "b": {"label": "light b"}}},
        {"id": "C2", "label": "priority", "kind": "priority", "changes_routes": False},
        {"id": "C3", "label": "speed", "kind": "speed", "changes_routes": True},
    ],
    "excluded_pairs": [{"items": ["C2", "C3"], "reason": "contradict each other"}],
}


@pytest.fixture
def catalog(tmp_path):
    path = tmp_path / "interventions.json"
    path.write_text(json.dumps(CATALOG), encoding="utf-8")
    return load_catalog(path)


# --- candidates ---

def test_singles_and_agreed_pairs_with_rejections_explained(catalog):
    planned, rejected = candidates(catalog, [["C1a", "C3"], ["C2", "C3"], ["C1a", "C1b"]])
    assert [c.name for c in planned] == ["C1a", "C1b", "C2", "C3", "C1a+C3"]
    reasons = {r.name: r.reason for r in rejected}
    assert "contradict each other" in reasons["C2+C3"]
    assert "picked twice" in reasons["C1a+C1b"]


def test_the_limit_is_visible_not_silent(catalog):
    planned, rejected = candidates(catalog, [["C1a", "C3"]], limit=3)
    assert [c.name for c in planned] == ["C1a", "C1b", "C2"]
    assert {r.name for r in rejected} == {"C3", "C1a+C3"}
    assert all("limit" in r.reason for r in rejected)


# --- traffic levels ---

def write_trips(path, n=10):
    root = ET.Element("routes")
    for i in range(n):
        trip = ET.SubElement(root, "trip", {"id": f"t{i}", "depart": f"{i * 10}.0", "from": "a", "to": "b"})
        ET.SubElement(trip, "param", {"key": "group", "value": "a->b"})
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def read_trips(path):
    return [t.attrib for t in ET.parse(path).getroot().iter("trip")]


def test_lower_level_keeps_a_fixed_subset(tmp_path):
    write_trips(tmp_path / "trips.xml")
    assert scale_trips(tmp_path / "trips.xml", tmp_path / "low.xml", 0.8) == 8
    low = read_trips(tmp_path / "low.xml")
    assert {t["id"] for t in low} < {f"t{i}" for i in range(10)}
    departs = [float(t["depart"]) for t in low]
    assert departs == sorted(departs)


def test_higher_level_copies_trips_inside_the_same_window(tmp_path):
    write_trips(tmp_path / "trips.xml")
    assert scale_trips(tmp_path / "trips.xml", tmp_path / "high.xml", 1.2) == 12
    high = ET.parse(tmp_path / "high.xml").getroot().findall("trip")
    copies = [t for t in high if t.attrib["id"].endswith("x")]
    assert len(copies) == 2
    for copy in copies:
        assert (copy.attrib["from"], copy.attrib["to"]) == ("a", "b")
        assert copy.find("param").attrib["value"] == "a->b"  # same group as the original
        assert 0.0 <= float(copy.attrib["depart"]) <= 90.0
    departs = [float(t.attrib["depart"]) for t in high]
    assert departs == sorted(departs)


def test_scaling_is_repeatable(tmp_path):
    write_trips(tmp_path / "trips.xml")
    scale_trips(tmp_path / "trips.xml", tmp_path / "one.xml", 1.2)
    scale_trips(tmp_path / "trips.xml", tmp_path / "two.xml", 1.2)
    assert (tmp_path / "one.xml").read_bytes() == (tmp_path / "two.xml").read_bytes()


def test_level_one_is_the_same_demand(tmp_path):
    write_trips(tmp_path / "trips.xml")
    scale_trips(tmp_path / "trips.xml", tmp_path / "same.xml", 1.0)
    assert read_trips(tmp_path / "same.xml") == read_trips(tmp_path / "trips.xml")


# --- judging ---

def run(name, mean, groups, passed=True, level=1.0, seed=42, reasons=()):
    return RunSummary(name, level, seed, passed, tuple(reasons), mean, groups)


BASE_GROUPS = {"g1": 50.0, "g2": 80.0}


def hand_example():
    """B: mean 100 s. Changes against B, worked out by hand:

    X  1 change   mean -10   worst group +10 (g1)  -> best mean
    Y  1 change   mean  -5   worst group  +2 (g1)  -> best for groups
    Z  1 change   mean -20   but trips unfinished  -> invalid, never chosen
    W  2 changes  mean  -8   worst group +12       -> dominated by X
    V  1 change   mean  +1   worst group +0.5      -> dominated by B (doing nothing)
    """
    planned = [Candidate((n,)) for n in "XYZV"] + [Candidate(("X", "W"))]
    runs = [
        run("B", 100.0, BASE_GROUPS),
        run("X", 90.0, {"g1": 60.0, "g2": 70.0}),
        run("Y", 95.0, {"g1": 52.0, "g2": 79.0}),
        run("Z", 80.0, {"g1": 40.0, "g2": 60.0}, passed=False, reasons=["unfinished"]),
        run("V", 101.0, {"g1": 50.0, "g2": 80.5}),
        run("X+W", 92.0, {"g1": 62.0, "g2": 75.0}),
    ]
    return planned, runs


def test_hand_example_scores():
    planned, runs = hand_example()
    verdicts = {v.name: v for v in judge(planned, runs, (1.0,), (42,))}
    assert verdicts["X"].mean_change_s == -10 and verdicts["X"].worst_group_change_s == 10
    assert verdicts["X"].worst_group == "g1"
    assert verdicts["Y"].mean_change_s == -5 and verdicts["Y"].worst_group_change_s == 2
    assert verdicts["X+W"].dominated_by == "X"
    assert verdicts["V"].dominated_by == "B"


def test_an_invalid_candidate_is_never_recommended_even_if_fastest():
    planned, runs = hand_example()
    verdicts = {v.name: v for v in judge(planned, runs, (1.0,), (42,))}
    assert not verdicts["Z"].valid
    assert "unfinished" in verdicts["Z"].why_invalid[0]
    assert "Z" not in [v.name for v in finalists(verdicts.values())]


def test_finalists_are_the_best_of_each_objective():
    planned, runs = hand_example()
    chosen = {v.name: v.finalist_for for v in finalists(judge(planned, runs, (1.0,), (42,)))}
    # X: best mean, and of the 1-change front (X, Y) it wins the tie on mean.
    assert chosen == {"X": ["mean_change_s", "changes"], "Y": ["worst_group_change_s"]}


def test_a_missing_run_makes_a_candidate_incomplete():
    planned = [Candidate(("X",))]
    runs = [run("B", 100.0, BASE_GROUPS), run("B", 110.0, BASE_GROUPS, level=1.2),
            run("X", 90.0, BASE_GROUPS)]  # no X at 1.2
    (verdict,) = judge(planned, runs, (1.0, 1.2), (42,))
    assert not verdict.valid
    assert verdict.why_invalid == ["no result at traffic 1.2, seed 42"]
    assert finalists([verdict]) == []


def test_a_rejected_candidate_counts_as_failed():
    planned = [Candidate(("X",))]
    runs = [run("B", 100.0, BASE_GROUPS), RunSummary.failed("X", 1.0, 42, "cuts_access")]
    (verdict,) = judge(planned, runs, (1.0,), (42,))
    assert not verdict.valid and "cuts_access" in verdict.why_invalid[0]


def test_no_arrivals_in_a_group_is_not_a_zero_change():
    planned = [Candidate(("X",))]
    runs = [run("B", 100.0, {"g1": 50.0, "g2": None}), run("X", 95.0, {"g1": 49.0, "g2": 30.0})]
    (verdict,) = judge(planned, runs, (1.0,), (42,))
    assert verdict.worst_group_change_s == -1  # g2 is skipped: B had no arrivals there


def test_nothing_is_recommended_when_b_itself_failed():
    planned = [Candidate(("X",))]
    runs = [run("B", 100.0, BASE_GROUPS, passed=False, reasons=["teleports"]), run("X", 90.0, BASE_GROUPS)]
    (verdict,) = judge(planned, runs, (1.0,), (42,))
    assert not verdict.valid and "B did not pass" in verdict.why_invalid[0]


def test_a_level_where_b_fails_is_out_of_range_not_a_verdict():
    planned = [Candidate(("X",))]
    runs = [
        run("B", 100.0, BASE_GROUPS), run("X", 90.0, BASE_GROUPS),
        run("B", 300.0, BASE_GROUPS, level=1.2, passed=False, reasons=["teleports"]),
        run("X", 250.0, BASE_GROUPS, level=1.2, passed=False, reasons=["teleports"]),
    ]
    (verdict,) = judge(planned, runs, (1.0, 1.2), (42,))
    assert verdict.valid and verdict.compared_runs == 1 and verdict.mean_change_s == -10
    assert verdict.out_of_range == ["traffic 1.2, seed 42"]


def test_failing_where_b_passes_is_invalid():
    planned = [Candidate(("X",))]
    runs = [
        run("B", 100.0, BASE_GROUPS), run("X", 90.0, BASE_GROUPS),
        run("B", 120.0, BASE_GROUPS, level=1.2), run("X", 200.0, BASE_GROUPS, level=1.2, passed=False,
                                                       reasons=["unfinished"]),
    ]
    (verdict,) = judge(planned, runs, (1.0, 1.2), (42,))
    assert not verdict.valid and verdict.why_invalid == ["traffic 1.2, seed 42: unfinished"]


def test_a_finalist_that_fails_a_rerun_is_reported():
    planned, runs = hand_example()
    chosen = finalists(judge(planned, runs, (1.0,), (42,)))
    reruns = [run("B", 101.0, BASE_GROUPS, seed=43), run("X", 91.0, BASE_GROUPS, seed=43),
              run("Y", 96.0, BASE_GROUPS, seed=43, passed=False, reasons=["teleports"])]
    assert confirm(chosen, reruns) == {"Y": ["traffic 1, seed 43: teleports"]}


def test_a_rerun_where_b_also_fails_does_not_drop_a_finalist():
    planned, runs = hand_example()
    chosen = finalists(judge(planned, runs, (1.0,), (42,)))
    reruns = [run("B", 300.0, BASE_GROUPS, seed=43, passed=False, reasons=["teleports"]),
              run("Y", 280.0, BASE_GROUPS, seed=43, passed=False, reasons=["teleports"])]
    assert confirm(chosen, reruns) == {}


def test_counts_in_how_many_paired_runs_a_candidate_is_faster():
    planned = [Candidate(("X",))]
    runs = [run("B", 100.0, BASE_GROUPS, seed=42), run("X", 95.0, BASE_GROUPS, seed=42),
            run("B", 100.0, BASE_GROUPS, seed=43), run("X", 102.0, BASE_GROUPS, seed=43)]
    (verdict,) = judge(planned, runs, (1.0,), (42, 43))
    assert verdict.mean_change_s == -1.5 and verdict.faster_in_runs == 1 and verdict.compared_runs == 2
