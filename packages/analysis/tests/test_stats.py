"""The arithmetic behind the measurement report, without a database."""

import pytest

from analysis.stats import acceptance_problems, speedup


def test_speedup_is_the_median_ratio_with_the_widest_honest_range():
    result = speedup([40.0, 42.0, 44.0], [21.0, 22.0, 23.0])
    assert result["median"] == pytest.approx(42 / 22)
    assert result["min"] == pytest.approx(40 / 23)  # slowest many-worker run against the fastest single one
    assert result["max"] == pytest.approx(44 / 21)


def test_speedup_needs_runs_on_both_sides():
    with pytest.raises(ValueError):
        speedup([], [1.0])


def test_one_accepted_completion_per_job_passes():
    attempts = [{"job_id": "j1", "outcome": "lease_expired"}, {"job_id": "j1", "outcome": "succeeded"}]
    jobs = [{"id": "j1", "status": "succeeded", "attempt_id": "a2", "result_attempt_id": "a2"}]
    assert acceptance_problems(attempts, jobs) == []


def test_two_accepted_completions_or_a_stale_result_are_reported():
    attempts = [{"job_id": "j1", "outcome": "succeeded"}, {"job_id": "j1", "outcome": "succeeded"}]
    jobs = [{"id": "j1", "status": "succeeded", "attempt_id": "a2", "result_attempt_id": "a1"}]
    problems = acceptance_problems(attempts, jobs)
    assert any("2 succeeded attempts" in p for p in problems)
    assert any("not the accepted attempt" in p for p in problems)


def test_an_attempt_left_running_is_reported():
    assert acceptance_problems([{"job_id": "j1", "outcome": "running"}], []) == ["1 attempts still marked running"]


def test_naive_choices_show_what_ignoring_quality_or_levels_would_pick():
    from analysis.stats import naive_choices

    run = lambda c, level, mean, passed=True: {"candidate": c, "level": level, "seed": 42, "mean_time_s": mean,
                                                "passed": passed, "reasons": [] if passed else ["teleports"]}
    document = {"runs": [
        run("B", 0.8, 149.2), run("C2", 0.8, 148.6), run("C1a", 0.8, 158.4),
        run("B", 1.2, 298.7, False), run("C1a", 1.2, 266.2, False), run("C2", 1.2, 279.5, False),
    ]}
    low, high = naive_choices(document)
    assert low["fastest_valid"]["candidate"] == "C2" and low["fastest_valid"]["change_vs_B_s"] < 0
    # At 1.2 the fastest run teleports: it only looks faster because cars left the network.
    assert high["fastest_any"]["candidate"] == "C1a" and high["fastest_any"]["passed"] is False
    assert high["fastest_valid"] is None and high["B"]["passed"] is False
