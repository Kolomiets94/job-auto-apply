import os
from publication_filter import is_new_publication


def test_today_cutoff_uses_yekaterinburg_date(monkeypatch):
    from datetime import datetime, timedelta
    from publication_filter import LOCAL_TZ

    monkeypatch.setenv("MIN_PUBLICATION_DATE", "today")
    today = datetime.now(LOCAL_TZ).date().isoformat()
    yesterday = (datetime.now(LOCAL_TZ).date() - timedelta(days=1)).isoformat()
    assert is_new_publication({"published": today})
    assert not is_new_publication({"published": yesterday})


def test_publication_cutoff(monkeypatch):
    monkeypatch.setenv("MIN_PUBLICATION_DATE", "2026-10-14")
    assert is_new_publication({"published": "2026-10-14T00:00:00+05:00"})
    assert not is_new_publication({"published": "2026-10-13T23:59:00+05:00"})
    assert not is_new_publication({"published": ""})
    assert not is_new_publication({})
    assert not is_new_publication({"published": "unknown"})
    assert is_new_publication({"published": "Wed, 14 Oct 2026 12:00:00 +0500"})
    assert not is_new_publication({"published": "Tue, 13 Oct 2026 12:00:00 +0500"})


def test_publication_timezone(monkeypatch):
    monkeypatch.setenv("MIN_PUBLICATION_DATE", "2026-10-14")
    assert is_new_publication({"published": "2026-10-13T20:00:00Z"})
    assert not is_new_publication({"published": "2026-10-13T18:00:00Z"})


def test_publication_filter_diagnostics_explains_rejections(monkeypatch):
    from publication_filter import build_publication_filter_diagnostics

    monkeypatch.setenv("MIN_PUBLICATION_DATE", "2026-10-14")
    report = build_publication_filter_diagnostics([
        {"published": "2026-10-14"},
        {"published": "2026-10-13"},
        {},
        {"published": "not-a-date"},
    ])
    assert report == {
        "total": 4,
        "accepted": 1,
        "missing_date": 1,
        "invalid_date": 1,
        "older_than_cutoff": 1,
        "cutoff": "2026-10-14",
    }


def test_publication_filter_diagnostics_disabled_cutoff_accepts_missing_dates(monkeypatch):
    from publication_filter import build_publication_filter_diagnostics

    monkeypatch.delenv("MIN_PUBLICATION_DATE", raising=False)
    report = build_publication_filter_diagnostics([{}, {"published": "bad"}])
    assert report["accepted"] == 2
    assert report["missing_date"] == 0
    assert report["invalid_date"] == 0
    assert report["cutoff"] == "disabled"
