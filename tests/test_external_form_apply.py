import external_form_apply


def test_external_host_denied_by_default(monkeypatch):
    monkeypatch.delenv("EXTERNAL_APPLY_HOSTS", raising=False)
    assert not external_form_apply.allowed_host("https://example.org/apply")
    result = external_form_apply.apply_external({"apply_url": "https://example.org/apply"}, "Hello")
    assert result["reason"] == "external_host_not_allowlisted"


def test_external_host_requires_exact_https_allowlist(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org")
    assert external_form_apply.allowed_host("https://jobs.example.org/apply")
    assert not external_form_apply.allowed_host("http://jobs.example.org/apply")
    assert not external_form_apply.allowed_host("https://jobs.example.org.evil.test/apply")


def test_external_browser_disabled(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org")
    monkeypatch.delenv("AUTO_BROWSER_APPLY", raising=False)
    result = external_form_apply.apply_external({"apply_url": "https://jobs.example.org/apply"}, "Hello")
    assert result["reason"] == "browser_apply_disabled"


def test_external_form_direct_handler_requires_global_approval(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org")
    monkeypatch.setenv("AUTO_BROWSER_APPLY", "1")
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)
    result = external_form_apply.apply_external({"apply_url": "https://jobs.example.org/apply"}, "Hello")
    assert result["status"] == "SKIPPED"
    assert result["reason"] == "auto_apply_not_approved"


def test_ai_fill_only_engine_routes_without_auto_submission_approval(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org")
    monkeypatch.setenv("EXTERNAL_BROWSER_ENGINE", "ai_fill_only")
    monkeypatch.setenv("AI_FORM_FILL_ENABLED", "1")
    monkeypatch.delenv("AUTO_BROWSER_APPLY", raising=False)
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)

    def fake_fill(lead, proposal):
        return {"status": "NEEDS_CONFIRMATION", "reason": "ai_fields_filled_manual_review_required"}

    monkeypatch.setattr(
        "ai_playwright_fill_only.apply_external_with_ai_fill_only",
        fake_fill,
    )
    result = external_form_apply.apply_external(
        {"apply_url": "https://jobs.example.org/apply"}, "Cover letter"
    )
    assert result["reason"] == "ai_fields_filled_manual_review_required"



def test_browser_use_engine_routes_to_fill_only_without_submit_approval(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org")
    monkeypatch.setenv("EXTERNAL_BROWSER_ENGINE", "browser_use")
    monkeypatch.setenv("BROWSER_USE_FILL_ENABLED", "1")
    monkeypatch.delenv("AUTO_BROWSER_APPLY", raising=False)
    monkeypatch.delenv("AUTO_APPLY_APPROVED", raising=False)

    def fake_fill(lead, proposal):
        return {"status": "NEEDS_CONFIRMATION", "reason": "browser_use_fields_filled_manual_review_required"}

    monkeypatch.setattr("browser_use_form_agent.apply_external_with_browser_use", fake_fill)
    result = external_form_apply.apply_external(
        {"apply_url": "https://jobs.example.org/apply"}, "Cover letter"
    )
    assert result["reason"] == "browser_use_fields_filled_manual_review_required"
