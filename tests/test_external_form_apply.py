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


def test_external_host_rejects_malformed_ports_and_credentials(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org")
    assert not external_form_apply.allowed_host("https://jobs.example.org:bad/apply")
    assert not external_form_apply.allowed_host("https://user:pass@jobs.example.org/apply")
    assert not external_form_apply.allowed_host("https://jobs.example.org:444/apply")


def test_navigation_guard_stays_on_exact_original_ats_host(monkeypatch):
    monkeypatch.setenv("EXTERNAL_APPLY_HOSTS", "jobs.example.org,boards.greenhouse.io")
    assert external_form_apply._navigation_allowed(
        "https://jobs.example.org/apply/123", "jobs.example.org"
    )
    assert not external_form_apply._navigation_allowed(
        "https://boards.greenhouse.io/apply/123", "jobs.example.org"
    )
    assert not external_form_apply._navigation_allowed(
        "https://example.org/redirect", "jobs.example.org"
    )
    assert not external_form_apply._navigation_allowed(
        "http://jobs.example.org/apply/123", "jobs.example.org"
    )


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
