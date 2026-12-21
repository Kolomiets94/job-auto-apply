"""Regression tests for frontend job routing and manual-review policy."""
import pytest

from profit_ranker import rank_lead


def base_lead(**overrides):
    lead = {
        "source": "hh",
        "title": "Junior React Developer",
        "description": "React, TypeScript, JavaScript and REST API",
        "experience": "1-3 года",
        "work_mode": "remote",
        "location": "Россия",
        "salary": {"from": 60000, "to": 60000, "currency": "RUB", "period": "month"},
    }
    lead.update(overrides)
    return lead


def test_frontend_focused_full_stack_goes_to_manual_review():
    result = rank_lead(base_lead(
        title="Full Stack Developer (Frontend-focused)",
        description="Mostly React and TypeScript frontend development",
    ))
    assert result["manual_review_required"] is True
    assert result["eligible"] is False
    assert result["rank_reason"] == "Full Stack requires manual review"


def test_non_frontend_full_stack_is_rejected():
    result = rank_lead(base_lead(
        title="Full Stack Developer",
        description="Backend APIs, databases and infrastructure",
    ))
    assert result["eligible"] is False
    assert result["rank_reason"] == "non-target Full Stack role"


def test_unknown_work_mode_goes_to_manual_review():
    result = rank_lead(base_lead(work_mode="", schedule=""))
    assert result["manual_review_required"] is True
    assert result["rank_reason"] == "work format requires manual review"


def test_office_in_yekaterinburg_is_allowed_by_work_mode_gate():
    result = rank_lead(base_lead(work_mode="office", city="Екатеринбург"))
    assert result.get("rank_reason") != "office work is allowed only in Yekaterinburg"


def test_office_outside_yekaterinburg_is_rejected():
    result = rank_lead(base_lead(work_mode="office", city="Москва", location="Москва"))
    assert result["eligible"] is False
    assert result["rank_reason"] == "office work is excluded; fully remote only"


def test_explicitly_required_sql_is_rejected():
    result = rank_lead(base_lead(description="React developer. SQL is required."))
    assert result["eligible"] is False
    assert result["rank_reason"] == "SQL outside confirmed stack"


def test_optional_sql_does_not_block():
    result = rank_lead(base_lead(description="React developer. SQL is nice to have."))
    assert result.get("rank_reason") != "SQL requires manual review"


def test_ambiguous_sql_goes_to_manual_review():
    result = rank_lead(base_lead(description="React developer. Experience with SQL."))
    assert result["manual_review_required"] is True
    assert result["rank_reason"] == "SQL requires manual review"


@pytest.mark.parametrize("title", [
    "Data Scientist",
    "Инженер-разработчик дата платформы (Go/Kubernetes)",
    "Аналитик DWH",
    "Системный аналитик",
    "Customer Solution Architect (AMER)",
])
def test_non_frontend_specialties_are_rejected_before_ambiguous_sql(title):
    result = rank_lead(base_lead(
        title=title,
        description="SQL experience, data pipelines and reporting",
    ))
    assert result["eligible"] is False
    assert result["rank_reason"] == "non-target specialty"
    assert not result.get("manual_review_required", False)


def test_ambiguous_sql_still_routes_frontend_role_to_manual_review():
    result = rank_lead(base_lead(
        title="Junior React Developer",
        description="React, TypeScript. Experience with SQL.",
    ))
    assert result["manual_review_required"] is True
    assert result["rank_reason"] == "SQL requires manual review"


def test_full_stack_frontend_focus_still_requires_manual_review():
    result = rank_lead(base_lead(
        title="Fullstack-разработчик",
        description="Frontend-focused role with React and TypeScript; SQL experience.",
    ))
    assert result["manual_review_required"] is True
    assert result["rank_reason"] == "Full Stack requires manual review"
