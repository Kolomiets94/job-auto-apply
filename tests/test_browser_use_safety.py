from browser_use_form_agent import apply_external_with_browser_use


def test_browser_use_fails_closed_without_starting_agent(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("AUTO_BROWSER_APPLY", "1")
    result = apply_external_with_browser_use(
        {"apply_url": "https://jobs.example.org/apply", "title": "Engineer"},
        "Candidate cover letter",
    )
    assert result == {
        "status": "NEEDS_CONFIRMATION",
        "reason": "browser_use_requires_isolated_sandbox",
    }


def test_browser_use_rejects_non_https_url():
    result = apply_external_with_browser_use(
        {"apply_url": "http://jobs.example.org/apply"},
        "Candidate cover letter",
    )
    assert result == {
        "status": "NEEDS_CONFIRMATION",
        "reason": "invalid_external_application_url",
    }
