from profit_ranker import rank_lead


BASE = {
    "source": "hh",
    "title": "Junior React Developer",
    "description": "React TypeScript",
    "experience": "от 1 года",
    "work_mode": "REMOTE",
    "location": "Россия",
}


def test_optional_sql_advantage_does_not_block():
    result = rank_lead({**BASE, "requirements": "SQL is an advantage"})
    assert result["eligible"]
    assert not result.get("manual_review_required")


def test_russian_optional_sql_wording_does_not_block():
    result = rank_lead({**BASE, "requirements": "Знание SQL будет преимуществом"})
    assert result["eligible"]
    assert not result.get("manual_review_required")


def test_explicit_mandatory_sql_stays_blocked():
    result = rank_lead({**BASE, "requirements": "SQL is required"})
    assert not result["eligible"]
    assert result["rank_reason"] == "SQL outside confirmed stack"


def test_unqualified_sql_mention_stays_for_manual_review():
    result = rank_lead({**BASE, "requirements": "Experience with SQL databases"})
    assert not result["eligible"]
    assert result["manual_review_reason"] == "SQL requirement is ambiguous"
