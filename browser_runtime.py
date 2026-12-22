"""Browser connection factory for local or remote Playwright Chromium.

Set BROWSER_CDP_URL to use a hosted browser session (for example a
Browserless/Browserbase CDP endpoint). The endpoint is a secret and must never
be logged. If it is configured but unavailable, callers fail closed; there is
no silent fallback to a local browser.
"""
import os
from urllib.parse import urlsplit


class BrowserRuntimeError(RuntimeError):
    """The configured browser runtime could not be reached safely."""


def launch_browser(playwright):
    endpoint = os.getenv("BROWSER_CDP_URL", "").strip()
    timeout_raw = os.getenv("BROWSER_CDP_TIMEOUT_MS", "30000")
    try:
        timeout_ms = int(timeout_raw)
    except (TypeError, ValueError):
        timeout_ms = 30000
    timeout_ms = min(max(timeout_ms, 1000), 120000)

    if endpoint:
        parsed = urlsplit(endpoint)
        if parsed.scheme not in ("ws", "wss", "http", "https") or not parsed.netloc:
            raise BrowserRuntimeError("invalid_remote_browser_endpoint")
        try:
            return playwright.chromium.connect_over_cdp(endpoint, timeout=timeout_ms)
        except Exception as exc:
            raise BrowserRuntimeError("remote_browser_unavailable") from exc

    try:
        return playwright.chromium.launch(headless=os.getenv("BROWSER_HEADLESS", "1") != "0")
    except Exception as exc:
        raise BrowserRuntimeError("local_browser_unavailable") from exc
