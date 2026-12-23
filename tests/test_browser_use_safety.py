from browser_use_form_agent import (
    BrowserUseRequestPolicy,
    apply_external_with_browser_use,
    is_fillable_field,
)


def test_browser_use_fill_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("BROWSER_USE_FILL_ENABLED", raising=False)
    result = apply_external_with_browser_use(
        {"apply_url": "https://jobs.example.org/apply"},
        "Candidate cover letter",
    )
    assert result == {"status": "SHORTLISTED", "reason": "browser_use_fill_disabled"}


def test_browser_use_requires_workers_ai_credentials(monkeypatch):
    monkeypatch.setenv("BROWSER_USE_FILL_ENABLED", "1")
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    result = apply_external_with_browser_use(
        {"apply_url": "https://jobs.example.org/apply"},
        "Candidate cover letter",
    )
    assert result == {"status": "NEEDS_HUMAN", "reason": "cloudflare_workers_ai_credentials_missing"}


def test_browser_use_rejects_non_https_url(monkeypatch):
    monkeypatch.setenv("BROWSER_USE_FILL_ENABLED", "1")
    result = apply_external_with_browser_use(
        {"apply_url": "http://jobs.example.org/apply"},
        "Candidate cover letter",
    )
    assert result == {
        "status": "NEEDS_CONFIRMATION",
        "reason": "invalid_external_application_url",
    }


def test_fillable_field_allowlist_rejects_submit_and_non_text_controls():
    assert is_fillable_field("input", {"type": "text"})
    assert is_fillable_field("input", {"type": "email"})
    assert is_fillable_field("textarea", {})
    assert not is_fillable_field("input", {"type": "submit"})
    assert not is_fillable_field("input", {"type": "button"})
    assert not is_fillable_field("input", {"type": "file"})
    assert not is_fillable_field("input", {"type": "checkbox"})
    assert not is_fillable_field("select", {})
    assert not is_fillable_field("div", {"contenteditable": "true"})
    assert not is_fillable_field("input", {"type": "text", "readonly": "readonly"})
    assert not is_fillable_field("input", {"type": "text", "disabled": "disabled"})


def test_request_policy_allows_only_initial_same_origin_document_and_static_gets():
    url = "https://jobs.example.org/apply"
    policy = BrowserUseRequestPolicy(url)
    assert policy.allows("GET", "document", url)
    assert policy.allows("GET", "script", "https://jobs.example.org/assets/app.js")
    assert policy.allows("GET", "stylesheet", "https://jobs.example.org/assets/app.css")
    assert not policy.allows("GET", "xhr", "https://jobs.example.org/api/profile")
    assert not policy.allows("GET", "image", "https://cdn.example.net/logo.png")
    assert not policy.allows("POST", "xhr", "https://jobs.example.org/api/apply")
    assert not policy.allows("GET", "document", "https://jobs.example.org/other")

    policy.mark_dom_content_loaded()
    assert not policy.allows("GET", "script", "https://jobs.example.org/assets/later.js")
    assert not policy.allows("GET", "document", url)



def test_pinned_browser_use_action_agent_api_is_available():
    from browser_use import Agent, Browser, BrowserConfig, Controller
    from browser_use.browser.context import BrowserContext, BrowserContextConfig

    assert Agent is not None
    assert Browser is not None
    assert BrowserConfig is not None
    assert Controller is not None
    assert BrowserContext is not None
    assert BrowserContextConfig is not None
