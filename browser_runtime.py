"""Browser connection factory for local or remote Playwright Chromium.

Set BROWSER_PROVIDER=browser_use with BROWSER_USE_CDP_URL to connect to an
existing Browser Use Cloud session, or use BROWSER_CDP_URL for a generic CDP
endpoint. Endpoints are secrets and must never be logged. Remote connection
failures are closed; there is no silent fallback to a local browser.
"""
import os
from urllib.parse import urlsplit


class BrowserRuntimeError(RuntimeError):
    """The configured browser runtime could not be reached safely."""


def launch_browser(playwright):
    """Launch local Chromium or connect to a configured CDP browser.

    BROWSER_PROVIDER accepts:
      - local: bundled Chromium (default when no CDP endpoint is configured)
      - cdp: any trusted remote Chromium endpoint
      - browser_use: Browser Use Cloud's CDP endpoint

    Browser Use session provisioning is external; this adapter only connects to
    an already-created session and never logs endpoint credentials.
    """
    configured_endpoint = os.getenv("BROWSER_CDP_URL", "").strip()
    browser_use_endpoint = os.getenv("BROWSER_USE_CDP_URL", "").strip()
    provider = os.getenv("BROWSER_PROVIDER", "").strip().lower()
    if not provider:
        provider = (
            "browser_use" if browser_use_endpoint
            else "cdp" if configured_endpoint
            else "local"
        )

    if provider not in {"local", "cdp", "browser_use"}:
        raise BrowserRuntimeError("unsupported_browser_provider")

    if provider == "local":
        if configured_endpoint or browser_use_endpoint:
            raise BrowserRuntimeError("browser_provider_endpoint_conflict")
        endpoint = ""
    elif provider == "browser_use":
        endpoint = browser_use_endpoint or configured_endpoint
        if not endpoint:
            raise BrowserRuntimeError("browser_use_cdp_endpoint_missing")
    else:
        endpoint = configured_endpoint
        if not endpoint:
            raise BrowserRuntimeError("remote_browser_endpoint_missing")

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
