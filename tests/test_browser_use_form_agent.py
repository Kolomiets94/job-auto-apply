import browser_use_form_agent as adapter


def test_browser_use_requires_both_live_flags(monkeypatch):
    monkeypatch.setenv("AUTO_BROWSER_APPLY", "1")
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)
    monkeypatch.setenv("REMOTE_JOB_NAME", "Test Candidate")
    monkeypatch.setenv("REMOTE_JOB_EMAIL", "candidate@example.org")
    monkeypatch.setenv("REMOTE_JOB_PHONE", "+10000000000")
    result = adapter.apply_external_with_browser_use(
        {"apply_url": "https://jobs.lever.co/example/123"}, "Cover letter"
    )
    assert result == {"status": "SKIPPED", "reason": "auto_apply_not_approved"}


def test_browser_use_never_counts_model_claim_as_submitted(monkeypatch):
    from browser_use_form_agent import BrowserFormResult

    monkeypatch.setenv("AUTO_BROWSER_APPLY", "1")
    monkeypatch.setenv("AUTO_APPLY_APPROVED", "1")
    monkeypatch.setenv("REMOTE_JOB_NAME", "Test Candidate")
    monkeypatch.setenv("REMOTE_JOB_EMAIL", "candidate@example.org")
    monkeypatch.setenv("REMOTE_JOB_PHONE", "+10000000000")
    monkeypatch.setattr(adapter, "application_time_allowed", lambda: True)

    def fake_run(coro):
        coro.close()
        return BrowserFormResult(
            status="SUBMITTED",
            reason="agent_says_sent",
            confirmation_text="Thank you for applying",
            confirmation_url="https://jobs.lever.co/example/123/confirmation",
        )

    monkeypatch.setattr(adapter.asyncio, "run", fake_run)
    result = adapter.apply_external_with_browser_use(
        {"apply_url": "https://jobs.lever.co/example/123"}, "Cover letter"
    )
    assert result["status"] == "NEEDS_CONFIRMATION"
    assert result["reason"] == "browser_use_submission_requires_independent_verification"
    assert result["detail"] == "Thank you for applying"


def test_invalid_scheme_is_rejected_before_agent(monkeypatch):
    result = adapter.apply_external_with_browser_use(
        {"apply_url": "http://jobs.lever.co/example/123"}, "Cover letter"
    )
    assert result == {
        "status": "NEEDS_CONFIRMATION",
        "reason": "invalid_external_application_url",
    }
