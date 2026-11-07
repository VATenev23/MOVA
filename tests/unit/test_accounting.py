from simulation.accounting import (
    ALL_GROUPS,
    ARRIVED,
    MISSING,
    NOT_DEPARTED,
    RUNNING,
    UNROUTABLE,
    classify,
    compare_groups,
    percentile_nearest_rank,
    quality_reasons,
    summarize,
)
from simulation.outputs import ExpectedTrip, TripRecord

END = 1000.0


def trip(id_, group="a->b", depart=0.0):
    return ExpectedTrip(id_, group, depart)


def record(id_, depart=0.0, delay=0.0, arrival=-1.0, duration=0.0):
    return TripRecord(id_, depart, delay, arrival, duration)


def test_every_trip_gets_exactly_one_status():
    expected = [trip("arr"), trip("run", depart=100), trip("nodep", depart=200),
                trip("noroute"), trip("lost")]
    routed = {"arr", "run", "nodep", "lost"}
    records = [
        record("arr", depart=5, delay=5, arrival=65, duration=60),
        record("run", depart=100, arrival=-1, duration=900),
        record("nodep", depart=-1, arrival=-1),
    ]
    outcomes, unexpected = classify(expected, routed, records, END)

    status = {o.id: o.status for o in outcomes}
    assert status == {"arr": ARRIVED, "run": RUNNING, "nodep": NOT_DEPARTED,
                      "noroute": UNROUTABLE, "lost": MISSING}
    assert unexpected == []
    m = summarize(outcomes)[ALL_GROUPS]
    assert m.arrived + m.running + m.not_departed + m.unroutable + m.missing == m.expected == 5


def test_travel_time_includes_depart_delay_and_bounds_use_desired_depart():
    expected = [trip("arr"), trip("run", depart=100)]
    records = [record("arr", depart=5, delay=5, arrival=65, duration=60),
               record("run", depart=100, arrival=-1)]
    outcomes, _ = classify(expected, {"arr", "run"}, records, END)
    by_id = {o.id: o for o in outcomes}
    assert by_id["arr"].travel_time == 65  # 60 s driving + 5 s waiting to enter
    assert by_id["run"].time_lower_bound == END - 100

    m = summarize(outcomes)[ALL_GROUPS]
    assert m.total_time == 65 + 900
    assert m.total_time_is_lower_bound


def test_unexpected_records_are_reported():
    _, unexpected = classify([trip("a")], {"a"}, [record("a", arrival=10, duration=10),
                                                  record("ghost", arrival=5)], END)
    assert unexpected == ["ghost"]


def test_no_arrivals_gives_none_not_zero():
    outcomes, _ = classify([trip("x")], set(), [], END)
    m = summarize(outcomes)[ALL_GROUPS]
    assert m.mean_time is None
    assert m.p90_time is None
    assert m.completion_rate == 0


def test_p90_nearest_rank():
    assert percentile_nearest_rank([], 90) is None
    assert percentile_nearest_rank([7.0], 90) == 7.0
    values = [float(v) for v in range(1, 11)]  # 1..10
    assert percentile_nearest_rank(values, 90) == 9.0
    assert percentile_nearest_rank(values, 100) == 10.0


def test_groups_are_kept_separate():
    expected = [trip("a1", "in->out"), trip("s1", "in->spur")]
    outcomes, _ = classify(expected, {"a1"}, [record("a1", arrival=50, duration=50)], END)
    metrics = summarize(outcomes)
    assert metrics["in->out"].completion_rate == 1.0
    assert metrics["in->spur"].unroutable == 1
    assert metrics[ALL_GROUPS].expected == 2


def test_quality_fails_on_incomplete_runs_and_teleports():
    outcomes, _ = classify([trip("a"), trip("b")], {"a"},
                           [record("a", arrival=10, duration=10)], END)
    m = summarize(outcomes)[ALL_GROUPS]
    assert quality_reasons(m, teleports=0, unexpected_ids=[]) == ["1 trips have no route"]

    ok, _ = classify([trip("a")], {"a"}, [record("a", arrival=10, duration=10)], END)
    m_ok = summarize(ok)[ALL_GROUPS]
    assert quality_reasons(m_ok, 0, []) == []
    assert quality_reasons(m_ok, 2, []) == ["2 teleports"]


def test_comparison_handles_zero_and_missing_base():
    full, _ = classify([trip("a")], {"a"}, [record("a", arrival=0, duration=0)], END)
    slower, _ = classify([trip("a")], {"a"}, [record("a", arrival=30, duration=30)], END)
    none, _ = classify([trip("a")], set(), [], END)

    zero_base = compare_groups(summarize(full), summarize(slower))[ALL_GROUPS]
    assert zero_base["mean_time_change"] == 30
    assert zero_base["mean_time_change_pct"] is None  # % of zero is meaningless

    lost = compare_groups(summarize(full), summarize(none))[ALL_GROUPS]
    assert lost["mean_time_change"] is None
    assert lost["completion_rate_change"] == -1.0
    assert lost["same_trips_completed"] is False
