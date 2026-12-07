import json

from browseract_discovery import _parse_jobs, discover_with_browseract


def test_parse_browseract_discovery_json_and_normalize():
    jobs = _parse_jobs(json.dumps({"jobs": [
        {"title": "React Developer", "url": "https://jobs.example/1",
         "company": "Example", "description": "React TypeScript"}
    ]}))
    assert len(jobs) == 1
    assert jobs[0]["source"] == "browseract"
    assert jobs[0]["title"] == "React Developer"
    assert jobs[0]["employer"] == "Example"


def test_parse_browseract_discovery_rejects_bad_urls_and_missing_titles():
    jobs = _parse_jobs({"jobs": [
        {"title": "No URL"},
        {"title": "Bad URL", "url": "javascript:alert(1)"},
        {"url": "https://jobs.example/3"},
    ]})
    assert jobs == []


def test_discovery_disabled_by_default(monkeypatch, capsys):
    monkeypatch.delenv("BROWSERACT_DISCOVERY_ENABLED", raising=False)
    assert discover_with_browseract([("react", "React frontend")]) == []
    assert "BROWSERACT_DISCOVERY_ENABLED is not 1" in capsys.readouterr().out


def test_discovery_uses_search_query_input_and_normalizes_result(monkeypatch):
    monkeypatch.setenv("BROWSERACT_DISCOVERY_ENABLED", "1")
    monkeypatch.setenv("BROWSERACT_API_KEY", "test-key")
    monkeypatch.setenv("BROWSERACT_DISCOVERY_WORKFLOW_ID", "search-flow")
    class FakeClient:
        def __init__(self): pass
        def run_task(self, workflow_id, params, **kwargs):
            assert workflow_id == "search-flow"
            assert params == [{"name": "search_query", "value": "React frontend remote"}]
            return {"id": "task-1"}
        def wait_for_task(self, task_id, **kwargs):
            return {"status": "finished", "output": {"string":
                '{"jobs":[{"title":"React","url":"https://jobs.example/1"}]}'}}
    monkeypatch.setattr("browseract_discovery.BrowserActClient", FakeClient)
    jobs = discover_with_browseract([("react", "React frontend remote")])
    assert len(jobs) == 1
    assert jobs[0]["source"] == "browseract"
