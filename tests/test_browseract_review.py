import pytest
from browseract_review import review_with_browseract

def test_browseract_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("BROWSERACT_ENABLED", raising=False)
    leads = [{"url": "https://example.test/job/1"}]
    assert review_with_browseract(leads) == leads
    assert "browseract_review" not in leads[0]

def test_browseract_runs_only_limited_jobs(monkeypatch):
    monkeypatch.setenv("BROWSERACT_ENABLED", "1")
    monkeypatch.setenv("BROWSERACT_API_KEY", "test-key")
    monkeypatch.setenv("BROWSERACT_WORKFLOW_ID", "workflow-1")
    monkeypatch.setenv("BROWSERACT_MAX_JOBS", "1")
    class FakeClient:
        def __init__(self): pass
        @staticmethod
        def configured_workflow_id(): return "workflow-1"
        def run_task(self, workflow_id, params, **kwargs):
            assert workflow_id == "workflow-1"
            assert params == [{"name": "job_url", "value": "https://example.test/job/1"}]
            return {"id": "task-1"}
        def wait_for_task(self, task_id, **kwargs):
            return {"id": task_id, "status": "finished", "output": {"string": '{"title":"Frontend"}', "files": []}}
    monkeypatch.setattr("browseract_review.BrowserActClient", FakeClient)
    leads = [{"url": "https://example.test/job/1"}, {"url": "https://example.test/job/2"}]
    reviewed = review_with_browseract(leads)
    assert reviewed[0]["browseract_review"]["status"] == "finished"
    assert reviewed[0]["browseract_review"]["result"] == '{"title":"Frontend"}'
    assert reviewed[1].get("browseract_review") is None

def test_browseract_failure_does_not_drop_lead(monkeypatch):
    monkeypatch.setenv("BROWSERACT_ENABLED", "1")
    monkeypatch.setenv("BROWSERACT_API_KEY", "test-key")
    monkeypatch.setenv("BROWSERACT_WORKFLOW_ID", "workflow-1")
    class FakeClient:
        def __init__(self): pass
        @staticmethod
        def configured_workflow_id(): return "workflow-1"
        def run_task(self, *args, **kwargs): raise RuntimeError("network")
    monkeypatch.setattr("browseract_review.BrowserActClient", FakeClient)
    leads = [{"url": "https://example.test/job/1"}]
    assert review_with_browseract(leads) is leads
    assert leads[0]["browseract_review"]["status"] == "failed"