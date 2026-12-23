import json

import app as app_module
import queue_store


def _isolated_db(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(queue_store, "DB_PATH", str(tmp_path / "run-results.sqlite3"))


def test_run_result_is_persisted_by_task_and_private_fields_are_excluded(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, tmp_path)
    report = {
        "stats": {"found": 12, "jobs_ranked": 2, "collection_errors": ["private error"],\n                  "source_collection_diagnostics": {\n                      "hh": {"status": "failed", "collected_count": 0, "error_count": 1,\n                             "error_reasons": ["HHAccessUnavailable HTTP 403"]},\n                      "remote_job_ru": {"status": "empty", "collected_count": 0, "error_count": 0,\n                                        "error_reasons": []},\n                  }},
        "shortlist": [{
            "title": "Junior React Developer", "company": "Example",
            "source": "remote_job_ru", "url": "https://example.test/jobs/123?tracking=secret",
            "profit_score": 72, "email": "candidate@example.test",
            "phone": "+79990000000", "cover_letter": "private text",
        }],
        "review_items": [{"title": "Frontend", "manual_review_reason": "work format unknown"}],
        "results": [{"title": "Junior React Developer", "status": "NEEDS_CONFIRMATION", "reason": "manual review", "phone": "+79990000000"}],
    }
    saved = queue_store.save_scheduled_run_result("manual:123:1", report)
    loaded = queue_store.get_scheduled_run_result("manual:123:1")
    assert loaded == saved
    assert loaded["stats"]["found"] == 12\n    assert loaded["stats"]["jobs_ranked"] == 2\n    assert loaded["stats"]["source_collection_diagnostics"]["hh"]["status"] == "failed"\n    assert loaded["stats"]["source_collection_diagnostics"]["hh"]["error_reasons"] == ["HHAccessUnavailable HTTP 403"]\n    assert loaded["stats"]["source_collection_diagnostics"]["remote_job_ru"]["status"] == "empty"\n    assert "collection_errors" not in loaded["stats"]
    assert loaded["shortlist"][0]["url"] == "https://example.test/jobs/123"
    assert "email" not in loaded["shortlist"][0]
    assert "phone" not in loaded["shortlist"][0]
    assert "cover_letter" not in loaded["shortlist"][0]
    assert "phone" not in loaded["results"][0]
    assert queue_store.get_scheduled_run_result("manual:999:1") is None


def test_run_result_endpoint_requires_workflow_oidc(monkeypatch):
    monkeypatch.setattr(app_module, "_scheduler_claims", lambda audience=None: None)
    response = app_module.app.test_client().get("/run/scheduled/result/manual:123:1")
    assert response.status_code == 401


def test_run_result_endpoint_returns_only_requested_saved_report(monkeypatch):
    seen = []
    monkeypatch.setattr(app_module, "_scheduler_claims", lambda audience=None: seen.append(audience) or {"repository": "Kolomiets94/job-auto-apply"})
    monkeypatch.setattr(queue_store, "get_scheduled_run_result", lambda task_id: {"task_id": task_id, "shortlist": []})
    response = app_module.app.test_client().get("/run/scheduled/result/manual:123:1")
    assert response.status_code == 200
    assert response.json["task_id"] == "manual:123:1"
    assert seen == ["https://job-freelance-hunter.onrender.com/run/scheduled/result"]


def test_run_result_endpoint_validates_task_id(monkeypatch):
    monkeypatch.setattr(app_module, "_scheduler_claims", lambda audience=None: {"repository": "Kolomiets94/job-auto-apply"})
    response = app_module.app.test_client().get("/run/scheduled/result/not-valid")
    assert response.status_code == 400


def test_run_result_endpoint_returns_404_for_older_runs_without_report(monkeypatch):
    monkeypatch.setattr(app_module, "_scheduler_claims", lambda audience=None: {"repository": "Kolomiets94/job-auto-apply"})
    monkeypatch.setattr(queue_store, "get_scheduled_run_result", lambda task_id: None)
    response = app_module.app.test_client().get("/run/scheduled/result/manual:123:1")
    assert response.status_code == 404
