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
        (50_000, 90_000),
        (40_000, 70_000),
        (70_000, 100_000),
    ],
)
def test_salary_interval_is_accepted_when_it_overlaps_working_band(low, high):
    assert salary_decision(salary_lead(low, high)) != "rejected"


@pytest.mark.parametrize(
    "low,high",
    [
        (30_000, 59_000),
        (81_000, 100_000),
    ],
)
def test_salary_interval_is_rejected_when_it_does_not_overlap_working_band(low, high):
    assert salary_decision(salary_lead(low, high)) == "rejected"


def test_open_upper_bound_is_treated_as_unbounded():
    assert salary_decision(salary_lead(50_000, None)) != "rejected"
    assert salary_decision(salary_lead(90_000, None)) == "rejected"


def test_open_lower_bound_is_treated_as_unbounded():
    assert salary_decision(salary_lead(None, 50_000)) == "rejected"
    assert salary_decision(salary_lead(None, 70_000)) != "rejected"


def test_internship_minimum_is_20k_inclusive():
    below = salary_lead(19_999, None, title="JavaScript/React разработчик (стажер)")
    at_floor = salary_lead(20_000, None, title="JavaScript/React разработчик (стажер)")
    assert salary_decision(below) == "rejected"
    assert salary_decision(at_floor) != "rejected"
    assert rank_lead(below)["eligible"] is False
    assert rank_lead(at_floor)["eligible"] is True


def test_internship_salary_from_40k_is_allowed():
    lead = salary_lead(40_000, None, title="JavaScript/React разработчик (стажер)")
    assert salary_decision(lead) == "eligible"


def test_salary_band_edges_are_inclusive():
    assert salary_decision(salary_lead(60_000, 80_000)) == "eligible"
    assert salary_decision(salary_lead(60_000, 60_000)) == "eligible"
    assert salary_decision(salary_lead(80_000, 80_000)) == "eligible"


def test_unknown_salary_policy_remains_permissive_for_placements():
    assert salary_decision({"source": "hh", "title": "React стажер"}) == "eligible"
    assert salary_decision({"source": "hh", "title": "Junior React Developer"}) == "manual_review"


def test_non_rub_salary_remains_manual_review():
    lead = {"source": "hh", "title": "Junior React Developer",
            "salary": {"from": 1_000, "to": 2_000, "currency": "USD"}}
    assert salary_decision(lead) == "manual_review"


def test_aston_employer_is_excluded():
    lead = salary_lead(70_000, 75_000)
    lead["company"] = "Aston"
    decision = rank_lead(lead)
    assert decision["eligible"] is False
    assert decision["rank_reason"] == "excluded employer"


def test_aston_in_company_name_is_excluded_case_insensitively():
    lead = salary_lead(70_000, 75_000)
    lead["company"] = "ASTON Technologies"
    decision = rank_lead(lead)
    assert decision["eligible"] is False
    assert decision["rank_reason"] == "excluded employer"
