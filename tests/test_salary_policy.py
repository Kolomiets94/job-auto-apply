import pytest

from salary_policy import salary_decision
from profit_ranker import rank_lead


def salary_lead(low=None, high=None, title="Junior React Developer"):
    salary = {"currency": "RUR"}
    if low is not None:
        salary["from"] = low
    if high is not None:
        salary["to"] = high
    return {"source": "hh", "title": title, "salary": salary, "work_mode": "REMOTE"}


@pytest.mark.parametrize(
    "low,high",
    [
        (50_000, 70_000),
        (50_000, 90_000),
        (40_000, 70_000),
        (70_000, 100_000),
    ],
)
def test_salary_interval_inside_or_overlapping_junior_band_is_not_rejected(low, high):
    assert salary_decision(salary_lead(low, high)) != "rejected"


@pytest.mark.parametrize(
    "low,high",
    [
        (30_000, 49_999),
        (70_001, 100_000),
    ],
)
def test_salary_interval_outside_junior_band_is_rejected(low, high):
    assert salary_decision(salary_lead(low, high)) == "rejected"


def test_open_upper_bound_is_treated_as_unbounded():
    assert salary_decision(salary_lead(50_000, None)) == "manual_review"
    assert salary_decision(salary_lead(90_000, None)) == "rejected"


def test_open_lower_bound_is_treated_as_unbounded():
    assert salary_decision(salary_lead(None, 50_000)) == "manual_review"
    assert salary_decision(salary_lead(None, 70_000)) == "manual_review"


def test_internship_uses_zero_to_50000_band():
    accepted = salary_lead(0, 50_000, title="JavaScript/React разработчик (стажер)")
    rejected = salary_lead(50_001, 60_000, title="JavaScript/React разработчик (стажер)")
    assert salary_decision(accepted) == "eligible"
    assert salary_decision(rejected) == "rejected"
    assert rank_lead(accepted)["eligible"]
    assert not rank_lead(rejected)["eligible"]


def test_salary_band_edges_are_inclusive():
    assert salary_decision(salary_lead(50_000, 70_000)) == "eligible"
    assert salary_decision(salary_lead(50_000, 50_000)) == "eligible"
    assert salary_decision(salary_lead(70_000, 70_000)) == "eligible"


def test_unknown_salary_policy_remains_permissive_for_placements():
    assert salary_decision({"source": "hh", "title": "React стажер"}) == "eligible"
    assert salary_decision({"source": "hh", "title": "Junior React Developer"}) == "manual_review"


def test_non_rub_salary_remains_manual_review():
    lead = {"source": "hh", "title": "Junior React Developer",
            "salary": {"from": 1_000, "to": 2_000, "currency": "USD"}}
    assert salary_decision(lead) == "manual_review"
