"""Scheduled and manual HTTP calls must remain draft-only and idempotent."""

import sqlite3

import app as service
import queue_store


def _claims(event_name="schedule", run_id="12345", run_attempt="1"):
    return {"event_name": event_name, "run_id": run_id, "run_attempt": run_attempt}


def test_scheduled_trigger_is_authenticated_draft_only_and_idempotent(monkeypatch, tmp_path):
    path = tmp_path / "scheduled.db"
    monkeypatch.setattr(service, "_scheduler_claims", lambda: _claims())
    monkeypatch.setenv("DATABASE_URL", "configured-for-test")
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setattr(queue_store, "_db", lambda: sqlite3.connect(path))
    runs = []

    class ImmediateThread:
        def __init__(self, target, **kwargs):
            self.target = target
        def start(self):
            self.target()

    monkeypatch.setattr(service.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(service, "run_worker", lambda: runs.append(True) or {"stats": {}})
    client = service.app.test_client()
    monkeypatch.setattr(service, "_scheduler_claims", lambda: None)
    assert client.post("/run/scheduled").status_code == 401
    monkeypatch.setattr(service, "_scheduler_claims", lambda: _claims())
    assert client.post("/run/scheduled").status_code == 202
    assert client.post("/run/scheduled").json["status"] == "already_started"
    assert runs == [True]
    monkeypatch.setenv("DRY_RUN", "0")
    assert client.post("/run/scheduled").status_code == 409
    assert runs == [True]


def test_manual_dispatch_runs_are_unique_within_same_hour(monkeypatch, tmp_path):
    path = tmp_path / "manual.db"
    monkeypatch.setattr(service, "_scheduler_claims", lambda: _claims("workflow_dispatch", "9001", "1"))
    monkeypatch.setenv("DATABASE_URL", "configured-for-test")
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setattr(queue_store, "_db", lambda: sqlite3.connect(path))
    runs = []

    class ImmediateThread:
        def __init__(self, target, **kwargs):
            self.target = target
        def start(self):
            self.target()

    monkeypatch.setattr(service.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(service, "run_worker", lambda: runs.append(True) or {"stats": {}})
    client = service.app.test_client()
    first = client.post("/run/scheduled")
    assert first.status_code == 202
    assert first.json["run_id"] == "9001"
    assert client.post("/run/scheduled").json["status"] == "already_started"
    monkeypatch.setattr(service, "_scheduler_claims", lambda: _claims("workflow_dispatch", "9002", "1"))
    second = client.post("/run/scheduled")
    assert second.status_code == 202
    assert second.json["run_id"] == "9002"
    assert runs == [True, True]


def test_manual_dispatch_requires_verified_run_identity(monkeypatch):
    monkeypatch.setattr(service, "_scheduler_claims", lambda: _claims("workflow_dispatch", "", ""))
    monkeypatch.setenv("DATABASE_URL", "configured-for-test")
    monkeypatch.setenv("DRY_RUN", "1")
    response = service.app.test_client().post("/run/scheduled")
    assert response.status_code == 401
    assert response.json["error"] == "manual_run_identity_missing"


def test_scheduled_trigger_requires_persistent_storage(monkeypatch):
    monkeypatch.setattr(service, "_scheduler_claims", lambda: _claims())
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = service.app.test_client().post("/run/scheduled")
    assert response.status_code == 503
    assert response.json["error"] == "persistent_database_required"


def test_external_scheduler_trigger_requires_long_secret(monkeypatch):
    monkeypatch.setenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "short")
    response = service.app.test_client().post(
        "/run/scheduled/external",
        headers={"X-Hunter-Scheduler-Key": "short"},
    )
    assert response.status_code == 401


def test_external_scheduler_trigger_enqueues_and_wakes_idempotently(monkeypatch):
    monkeypatch.setenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "x" * 40)
    monkeypatch.setenv("DATABASE_URL", "configured-for-test")
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("HUNTER_SCHEDULED_QUEUE_ENABLED", "1")
    enqueued = []
    wakes = []
    monkeypatch.setattr(
        "scheduled_tasks.enqueue_scheduled_task",
        lambda task_id, payload: enqueued.append((task_id, payload)) or len(enqueued) == 1,
    )
    monkeypatch.setattr("scheduled_worker.start_one_task", lambda worker: wakes.append(worker))
    client = service.app.test_client()
    headers = {"X-Hunter-Scheduler-Key": "x" * 40}
    first = client.post("/run/scheduled/external", headers=headers)
    second = client.post("/run/scheduled/external", headers=headers)
    assert first.status_code == 202
    assert second.status_code == 200
    assert first.json["task_id"] == second.json["task_id"]
    assert [item[1]["event_name"] for item in enqueued] == ["external-cron", "external-cron"]
    assert len(wakes) == 2


def test_external_scheduler_trigger_fails_closed_when_queue_or_dry_run_disabled(monkeypatch):
    monkeypatch.setenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "x" * 40)
    monkeypatch.setenv("DATABASE_URL", "configured-for-test")
    headers = {"X-Hunter-Scheduler-Key": "x" * 40}
    client = service.app.test_client()
    monkeypatch.setenv("DRY_RUN", "0")
    assert client.post("/run/scheduled/external", headers=headers).status_code == 409
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("HUNTER_SCHEDULED_QUEUE_ENABLED", "0")
    assert client.post("/run/scheduled/external", headers=headers).status_code == 503


def test_external_scheduler_health_requires_secret(monkeypatch):
    monkeypatch.setenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "x" * 40)
    response = service.app.test_client().get("/run/scheduled/external/health")
    assert response.status_code == 401


def test_external_scheduler_health_confirms_latest_completed_task(monkeypatch):
    from datetime import datetime as RealDateTime, timezone

    class FixedDateTime(RealDateTime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 30, 7, 30, tzinfo=timezone.utc)

    monkeypatch.setattr(service, "datetime", FixedDateTime)
    monkeypatch.setenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "x" * 40)
    monkeypatch.setattr(
        "scheduled_tasks.scheduled_task_status",
        lambda task_id: {"id": task_id, "status": "completed"},
    )
    response = service.app.test_client().get(
        "/run/scheduled/external/health",
        headers={"X-Hunter-Scheduler-Key": "x" * 40},
    )
    assert response.status_code == 200
    assert response.json["task_id"] == "2026-11-30T07"
    assert response.json["telegram_confirmed"] is True


def test_external_scheduler_health_alerts_on_stale_missing_run(monkeypatch):
    from datetime import datetime as RealDateTime, timezone

    class FixedDateTime(RealDateTime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 30, 8, 20, tzinfo=timezone.utc)

    monkeypatch.setattr(service, "datetime", FixedDateTime)
    monkeypatch.setenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "x" * 40)
    monkeypatch.setattr("scheduled_tasks.scheduled_task_status", lambda task_id: None)
    response = service.app.test_client().get(
        "/run/scheduled/external/health",
        headers={"X-Hunter-Scheduler-Key": "x" * 40},
    )
    assert response.status_code == 503
    assert response.json["status"] == "missing"


def test_scheduler_oidc_allows_only_the_two_intended_workflows():
    hourly = {
        "repository": "Kolomiets94/job-auto-apply",
        "ref": "refs/heads/main",
        "workflow_ref": "Kolomiets94/job-auto-apply/.github/workflows/hourly-job-hunter.yml@refs/heads/main",
        "event_name": "schedule",
    }
    manual = {
        **hourly,
        "workflow_ref": "Kolomiets94/job-auto-apply/.github/workflows/run-hunter.yml@refs/heads/main",
        "event_name": "workflow_dispatch",
    }
    assert service._scheduler_workflow_allowed(hourly)
    assert service._scheduler_workflow_allowed(manual)


def test_scheduler_oidc_rejects_untrusted_workflow_or_event():
    claims = {
        "repository": "Kolomiets94/job-auto-apply",
        "ref": "refs/heads/main",
        "workflow_ref": "Kolomiets94/job-auto-apply/.github/workflows/unknown.yml@refs/heads/main",
        "event_name": "workflow_dispatch",
    }
    assert not service._scheduler_workflow_allowed(claims)
    claims["workflow_ref"] = "Kolomiets94/job-auto-apply/.github/workflows/run-hunter.yml@refs/heads/main"
    claims["event_name"] = "pull_request"
    assert not service._scheduler_workflow_allowed(claims)
