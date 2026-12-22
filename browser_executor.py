"""Stable, fail-closed contract for browser application adapters.

The executor deliberately does not choose a browser provider. It normalizes the
existing site-specific Playwright adapter result so a future remote executor can
be substituted without changing worker orchestration.
"""

from copy import deepcopy

ALLOWED_STATUSES = {
    "SUBMITTED",
    "SKIPPED",
    "NEEDS_HUMAN",
    "NEEDS_CONFIRMATION",
    "SHORTLISTED",
    "FAILED",
}


def normalize_browser_result(result):
    """Return a safe, predictable result mapping from a browser adapter.

    Unknown/malformed adapter output must never be interpreted as a successful
    application. Extra adapter metadata is retained for existing reporting.
    """
    if not isinstance(result, dict):
        return {
            "status": "FAILED",
            "reason": "invalid_browser_executor_result",
        }

    normalized = deepcopy(result)
    status = str(normalized.get("status") or "").strip().upper()
    reason = str(normalized.get("reason") or "").strip()

    if status not in ALLOWED_STATUSES:
        return {
            "status": "NEEDS_CONFIRMATION",
            "reason": "unknown_browser_executor_status",
            "reported_status": status[:40],
        }

    if not reason:
        return {
            "status": "NEEDS_CONFIRMATION",
            "reason": "browser_executor_reason_missing",
        }

    normalized["status"] = status
    normalized["reason"] = reason[:160]
    return normalized
