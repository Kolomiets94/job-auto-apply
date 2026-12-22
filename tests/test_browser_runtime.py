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
