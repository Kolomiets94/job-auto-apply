import pytest

from browseract_client import BrowserActClient, BrowserActError


class FakeResponse:
    content = b'{"id":"task-123","status":"running"}'

    def raise_for_status(self):
        pass

    def json(self):
        return {"id": "task-123", "status": "running"}


class FakeSession:
    def __init__(self):
        self.headers = {}
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return FakeResponse()


def test_run_task_sends_workflow_and_parameters():
    session = FakeSession()
    client = BrowserActClient("test-key", session=session)

    result = client.run_task(
        "workflow-1",
        [{"name": "job_url", "value": "https://example.test/job/1"}],
        profile_id="profile-1",
        save_browser_data=True,
    )

    assert result["id"] == "task-123"
    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url.endswith("/v2/workflow/run-task")
    assert kwargs["json"]["workflow_id"] == "workflow-1"
    assert kwargs["json"]["input_parameters"] == [
        {"name": "job_url", "value": "https://example.test/job/1"}
    ]
    assert kwargs["json"]["profile_id"] == "profile-1"
    assert session.headers["Authorization"] == "Bearer test-key"


def test_api_key_is_required():
    with pytest.raises(BrowserActError, match="BROWSERACT_API_KEY"):
        BrowserActClient("")


def test_input_parameter_name_is_required():
    client = BrowserActClient("test-key", session=FakeSession())
    with pytest.raises(BrowserActError, match="needs a name"):
        client.run_task("workflow-1", [{"value": "x"}])


def test_workflow_id_is_required(monkeypatch):
    monkeypatch.delenv("BROWSERACT_WORKFLOW_ID", raising=False)
    client = BrowserActClient("test-key", session=FakeSession())
    with pytest.raises(BrowserActError, match="BROWSERACT_WORKFLOW_ID"):
        client.run_task()


def test_wait_for_task_returns_when_human_interaction_pauses_workflow():
    client = BrowserActClient("test-key", session=FakeSession())
    client.get_task = lambda task_id: {"id": task_id, "status": "paused"}

    result = client.wait_for_task("task-paused", poll_interval=0.01, timeout=1)

    assert result["status"] == "paused"
    assert result["id"] == "task-paused"


def test_wait_for_task_polls_through_pausing_until_paused(monkeypatch):
    client = BrowserActClient("test-key", session=FakeSession())
    statuses = iter(["pausing", "paused"])
    calls = []

    def get_task(task_id):
        status = next(statuses)
        calls.append(status)
        return {"id": task_id, "status": status}

    client.get_task = get_task
    monkeypatch.setattr("browseract_client.time.sleep", lambda _seconds: None)

    result = client.wait_for_task("task-pausing", poll_interval=0.01, timeout=1)

    assert calls == ["pausing", "paused"]
    assert result["status"] == "paused"
