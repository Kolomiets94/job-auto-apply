from concurrent.futures import Future

import worker


def test_enrichment_deadline_returns_original_leads_for_pending_tasks(monkeypatch):
    first = {"source": "hh", "title": "Junior React", "url": "https://hh.ru/vacancy/1"}
    second = {"source": "jobicy", "title": "Junior Frontend", "url": "https://jobicy.com/jobs/2"}
    third = {"source": "remote_job_ru", "title": "Junior React", "url": "https://remote-job.ru/vacancy/show/3"}

    completed = Future()
    completed.set_result({**first, "description": "React TypeScript", "enriched": True})
    failed = Future()
    failed.set_exception(RuntimeError("private source exception"))
    pending = Future()

    class FakeExecutor:
        def __init__(self, max_workers):
            assert max_workers == 3
            self.submitted = 0
            self.shutdown_args = None

        def submit(self, fn, lead):
            future = [completed, failed, pending][self.submitted]
            self.submitted += 1
            return future

        def shutdown(self, wait, cancel_futures):
            self.shutdown_args = (wait, cancel_futures)

    executor = FakeExecutor(max_workers=3)
    monkeypatch.setattr(worker, "ThreadPoolExecutor", lambda max_workers: executor)
    observed = {}

    def fake_wait(futures, timeout):
        observed["timeout"] = timeout
        return {completed, failed}, {pending}

    monkeypatch.setattr(worker, "wait", fake_wait)

    result = worker._enrich_with_progress(
        [first, second, third],
        lambda lead: lead,
        stage="test",
        max_workers=3,
        deadline_seconds=7,
    )

    assert result[0]["enriched"] is True
    assert result[1]["enrichment_error"] == "enrichment_failed"
    assert result[2]["url"] == third["url"]
    assert result[2]["enrichment_error"] == "enrichment_deadline_exceeded"
    assert observed["timeout"] == 7
    assert pending.cancelled()
    assert executor.shutdown_args == (False, True)


def test_enrichment_deadline_is_non_negative(monkeypatch):
    lead = {"source": "hh", "title": "Junior React", "url": "https://hh.ru/vacancy/1"}
    completed = Future()
    completed.set_result(lead)

    class FakeExecutor:
        def __init__(self, max_workers):
            pass

        def submit(self, fn, item):
            return completed

        def shutdown(self, wait, cancel_futures):
            assert wait is False
            assert cancel_futures is True

    monkeypatch.setattr(worker, "ThreadPoolExecutor", FakeExecutor)
    observed = {}

    def fake_wait(futures, timeout):
        observed["timeout"] = timeout
        return {completed}, set()

    monkeypatch.setattr(worker, "wait", fake_wait)
    assert worker._enrich_with_progress(
        [lead], lambda item: item, deadline_seconds=-5
    ) == [lead]
    assert observed["timeout"] == 0
