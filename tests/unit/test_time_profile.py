"""The 10-minute profile (packages/contracts, "time_profile"), without SUMO."""

from simulation.accounting import ARRIVED, TripOutcome, time_profile
from simulation.outputs import ExpectedTrip


def trip(i, depart):
    return ExpectedTrip(id=f"t{i}", group="in->out", desired_depart=depart)


def done(i, time):
    return TripOutcome(id=f"t{i}", group="in->out", status=ARRIVED, travel_time=time, time_lower_bound=None)


def test_trips_go_to_the_step_of_their_desired_departure_and_add_up():
    expected = [trip(1, 0), trip(2, 599.9), trip(3, 600), trip(4, 1500)]
    outcomes = [done(1, 100), done(2, 200), done(3, 300),
                TripOutcome(id="t4", group="in->out", status="running", travel_time=None, time_lower_bound=2100)]
    profile = time_profile(expected, outcomes)
    assert [(b["begin_s"], b["departing"], b["arrived"], b["mean_time_s"]) for b in profile] == [
        (0, 2, 2, 150.0), (600, 1, 1, 300.0), (1200, 1, 0, None),  # null when none arrived, not 0
    ]
    assert sum(b["departing"] for b in profile) == len(expected)


def test_an_unroutable_trip_still_counts_as_departing():
    profile = time_profile([trip(1, 10)], [])
    assert profile == [{"begin_s": 0, "end_s": 600, "departing": 1, "arrived": 0, "mean_time_s": None}]
