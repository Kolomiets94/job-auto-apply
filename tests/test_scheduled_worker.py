import pytest
import queue_store
import scheduled_tasks
import scheduled_worker


def _isolated_db(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(queue_store, "DB_PATH", str(tmp_path / "worker.sqlite3"))


def _delivered_report():
    return {"summary_delivery": {"status": "SENT", "parts": 1}}


def test_supervised_worker_completes_persisted_task_only_after_telegram_delivery(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, tmp_path)
    monkeypatch.setenv("DRY_RUN", "1")
    scheduled_tasks.enqueue_scheduled_task("worker-run")
    calls = []

    def run():
        calls.append("ran")
        return _delivered_report()

    assert scheduled_worker.process_one("test-worker", run) is True
    assert calls == ["ran"]
    assert scheduled_tasks.scheduled_task_status("worker-run")["status"] == "completed"
    saved = queue_store.get_scheduled_run_result("worker-run")
    assert saved is not None
    assert saved["task_id"] == "worker-run"


def test_supervised_worker_retries_when_telegram_delivery_is_not_confirmed(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, tmp_path)
    monkeypatch.setenv("DRY_RUN", "1")
    scheduled_tasks.enqueue_scheduled_task("telegram-failed-run")

    with pytest.raises(RuntimeError, match="did not confirm Telegram summary delivery"):
        scheduled_worker.process_one(
            "test-worker",
            lambda: {"summary_delivery": {"status": "FAILED", "reason": "timeout"}},
        )

    status = scheduled_tasks.scheduled_task_status("telegram-failed-run")
    assert status["status"] == "pending"
    assert status["attempts"] == 1
    assert "Telegram" in status["last_error"]


def test_supervised_worker_fails_closed_without_dry_run(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, tmp_path)
    monkeypatch.delenv("DRY_RUN", raising=False)
    scheduled_tasks.enqueue_scheduled_task("unsafe-run")
    calls = []
    with pytest.raises(RuntimeError, match="requires DRY_RUN=1"):
        scheduled_worker.process_one("test-worker", lambda: calls.append("ran"))
    assert calls == []
    status = scheduled_tasks.scheduled_task_status("unsafe-run")
    assert status["status"] == "pending"
    assert status["attempts"] == 1


def test_free_tier_trigger_starts_one_task_in_background(monkeypatch):
    calls = []

    class ImmediateThread:
        def __init__(self, target, name, daemon):
            self.target = target
            self.name = name
            self.daemon = daemon

        def start(self):
            self.target()

    monkeypatch.setattr(scheduled_worker.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(
        scheduled_worker, "process_one",
        lambda worker_id, run_worker: calls.append((worker_id, run_worker)),
    )
    run_callback = lambda: None

    thread = scheduled_worker.start_one_task(run_callback)

    assert thread.name == "hunter-queued-task"
    assert thread.daemon is True
    assert len(calls) == 1
    assert calls[0][0]
    assert calls[0][1] is run_callback



def test_free_tier_trigger_does_not_start_parallel_workers(monkeypatch):
    scheduled_worker._START_LOCK = scheduled_worker.threading.Lock()
    threads = []

    class DeferredThread:
        def __init__(self, target, name, daemon):
            self.target = target
            self.name = name
            self.daemon = daemon

        def start(self):
            threads.append(self)

    monkeypatch.setattr(scheduled_worker.threading, "Thread", DeferredThread)
    monkeypatch.setattr(scheduled_worker, "process_one", lambda *_: True)

    first = scheduled_worker.start_one_task(lambda: None)
    second = scheduled_worker.start_one_task(lambda: None)

    assert first is threads[0]
    assert second is None
    assert len(threads) == 1

    first.target()
    third = scheduled_worker.start_one_task(lambda: None)
    assert third is threads[1]
    third.target()


def test_draft_worker_completes_without_outbound_telegram(monkeypatch, tmp_path):
    _isolated_db(monkeypatch, tmp_path)
    monkeypatch.setenv("DRY_RUN", "1")
    scheduled_tasks.enqueue_scheduled_task("draft-without-telegram")

    report = {"summary_delivery": {
        "status": "SKIPPED",
        "reason": "dry_run_notifications_disabled",
    }}
    assert scheduled_worker.process_one("test-worker", lambda: report) is True
    assert scheduled_tasks.scheduled_task_status("draft-without-telegram")["status"] == "completed"
