from unittest.mock import Mock

from browser_runtime import BrowserRuntimeError, launch_browser


def test_uses_remote_cdp_when_endpoint_is_configured(monkeypatch):
    endpoint = "wss://browser.example/session?token=secret"
    monkeypatch.setenv("BROWSER_CDP_URL", endpoint)
    playwright = Mock()
    browser = object()
    playwright.chromium.connect_over_cdp.return_value = browser

    assert launch_browser(playwright) is browser
    playwright.chromium.connect_over_cdp.assert_called_once_with(endpoint, timeout=30000)
    playwright.chromium.launch.assert_not_called()


def test_remote_endpoint_failure_does_not_fall_back_to_local(monkeypatch):
    monkeypatch.setenv("BROWSER_CDP_URL", "wss://browser.example/session")
    playwright = Mock()
    playwright.chromium.connect_over_cdp.side_effect = OSError("private details")

    try:
        launch_browser(playwright)
        assert False, "expected BrowserRuntimeError"
    except BrowserRuntimeError as exc:
        assert str(exc) == "remote_browser_unavailable"

    playwright.chromium.launch.assert_not_called()


def test_invalid_remote_endpoint_fails_closed(monkeypatch):
    monkeypatch.setenv("BROWSER_CDP_URL", "file:///tmp/browser")
    playwright = Mock()
    try:
        launch_browser(playwright)
        assert False, "expected BrowserRuntimeError"
    except BrowserRuntimeError as exc:
        assert str(exc) == "invalid_remote_browser_endpoint"

    playwright.chromium.launch.assert_not_called()


def test_uses_local_playwright_when_remote_endpoint_is_absent(monkeypatch):
    monkeypatch.delenv("BROWSER_CDP_URL", raising=False)
    monkeypatch.setenv("BROWSER_HEADLESS", "1")
    playwright = Mock()
    browser = object()
    playwright.chromium.launch.return_value = browser

    assert launch_browser(playwright) is browser
    playwright.chromium.launch.assert_called_once_with(headless=True)
    playwright.chromium.connect_over_cdp.assert_not_called()


def test_remote_timeout_is_bounded(monkeypatch):
    monkeypatch.setenv("BROWSER_CDP_URL", "wss://browser.example/session")
    monkeypatch.setenv("BROWSER_CDP_TIMEOUT_MS", "999999")
    playwright = Mock()

    launch_browser(playwright)
    playwright.chromium.connect_over_cdp.assert_called_once_with(
        "wss://browser.example/session", timeout=120000
    )



def test_browser_use_provider_connects_to_its_cdp_endpoint(monkeypatch):
    endpoint = "wss://browser-use.example/session?token=secret"
    monkeypatch.setenv("BROWSER_PROVIDER", "browser_use")
    monkeypatch.setenv("BROWSER_USE_CDP_URL", endpoint)
    monkeypatch.delenv("BROWSER_CDP_URL", raising=False)
    playwright = Mock()
    browser = object()
    playwright.chromium.connect_over_cdp.return_value = browser

    assert launch_browser(playwright) is browser
    playwright.chromium.connect_over_cdp.assert_called_once_with(endpoint, timeout=30000)
    playwright.chromium.launch.assert_not_called()


def test_browser_use_provider_accepts_shared_cdp_endpoint(monkeypatch):
    endpoint = "wss://browser-use.example/session"
    monkeypatch.setenv("BROWSER_PROVIDER", "browser_use")
    monkeypatch.delenv("BROWSER_USE_CDP_URL", raising=False)
    monkeypatch.setenv("BROWSER_CDP_URL", endpoint)
    playwright = Mock()

    launch_browser(playwright)

    playwright.chromium.connect_over_cdp.assert_called_once_with(endpoint, timeout=30000)


def test_browser_use_provider_requires_endpoint(monkeypatch):
    monkeypatch.setenv("BROWSER_PROVIDER", "browser_use")
    monkeypatch.delenv("BROWSER_USE_CDP_URL", raising=False)
    monkeypatch.delenv("BROWSER_CDP_URL", raising=False)
    playwright = Mock()

    try:
        launch_browser(playwright)
        assert False, "expected BrowserRuntimeError"
    except BrowserRuntimeError as exc:
        assert str(exc) == "browser_use_cdp_endpoint_missing"

    playwright.chromium.launch.assert_not_called()


def test_local_provider_rejects_remote_endpoint_conflict(monkeypatch):
    monkeypatch.setenv("BROWSER_PROVIDER", "local")
    monkeypatch.setenv("BROWSER_CDP_URL", "wss://browser.example/session")
    playwright = Mock()

    try:
        launch_browser(playwright)
        assert False, "expected BrowserRuntimeError"
    except BrowserRuntimeError as exc:
        assert str(exc) == "browser_provider_endpoint_conflict"

    playwright.chromium.launch.assert_not_called()



def test_browser_use_endpoint_is_auto_detected(monkeypatch):
    endpoint = "wss://browser-use.example/auto-session"
    monkeypatch.delenv("BROWSER_PROVIDER", raising=False)
    monkeypatch.delenv("BROWSER_CDP_URL", raising=False)
    monkeypatch.setenv("BROWSER_USE_CDP_URL", endpoint)
    playwright = Mock()

    launch_browser(playwright)

    playwright.chromium.connect_over_cdp.assert_called_once_with(endpoint, timeout=30000)
    playwright.chromium.launch.assert_not_called()
