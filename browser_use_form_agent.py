"""Fail-closed entry point for the experimental Browser Use adapter.

Browser Use 1.0 runs model-authored Python in its agent loop and exposes raw
browser/CDP control. Prompt instructions and allowed_domains are not a
security boundary: they cannot guarantee that form-submission requests are
never sent. Do not start that runtime in the web service until it is moved to
an isolated worker with enforced outbound-network policy and a reviewed
browser action boundary.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit


def apply_external_with_browser_use(lead: dict[str, Any], proposal: str) -> dict[str, str]:
    """Fail closed: no browser or network activity is permitted in this service."""
    del proposal
    url = str(lead.get("apply_url") or lead.get("url") or "").strip()
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return {"status": "NEEDS_CONFIRMATION", "reason": "invalid_external_application_url"}

    return {
        "status": "NEEDS_CONFIRMATION",
        "reason": "browser_use_requires_isolated_sandbox",
    }
