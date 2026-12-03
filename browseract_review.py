"""Optional BrowserAct review stage for shortlisted job URLs.

This stage only runs a published BrowserAct workflow and records its result.
It never submits applications or changes eligibility/ranking decisions.
"""
from __future__ import annotations

import os
from typing import Any

from browseract_client import BrowserActClient, BrowserActError


def review_with_browseract(leads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach BrowserAct task metadata to at most the configured number of leads.

    Disabled by default. Set BROWSERACT_ENABLED=1, BROWSERACT_API_KEY and
    BROWSERACT_WORKFLOW_ID in the deployment environment to enable it.
    The published workflow must accept an input parameter named job_url.
    """
    if os.getenv("BROWSERACT_ENABLED", "0").strip() != "1":
        return leads

    try:
        client = BrowserActClient()
        workflow_id = client.configured_workflow_id()
    except BrowserActError as exc:
        print(f"[browseract] disabled for this run: {exc}", flush=True)
        return leads

    try:
        max_jobs = max(1, min(int(os.getenv("BROWSERACT_MAX_JOBS", "5")), 10))
        timeout = max(10, min(int(os.getenv("BROWSERACT_TASK_TIMEOUT", "180")), 600))
    except ValueError:
        print("[browseract] invalid limits; stage skipped", flush=True)
        return leads

    reviewed = 0
    for lead in leads:
        url = str(lead.get("url") or "").strip()
        if not url or reviewed >= max_jobs:
            continue
        try:
            task = client.run_task(
                workflow_id,
                [{"name": "job_url", "value": url}],
                save_browser_data=False,
            )
            task_id = str(task.get("id") or "").strip()
            if not task_id:
                raise BrowserActError("BrowserAct run response did not contain a task ID")
            result = client.wait_for_task(task_id, timeout=timeout)
            lead["browseract_review"] = {
                "task_id": task_id,
                "status": str(result.get("status") or "unknown").lower(),
                "result": (result.get("output") or {}).get("string")
                if isinstance(result.get("output"), dict)
                else result.get("output"),
                "output_files": (result.get("output") or {}).get("files", [])
                if isinstance(result.get("output"), dict) else [],
            }
            reviewed += 1
            print(f"[browseract] review completed: {lead['browseract_review']['status']}", flush=True)
        except Exception as exc:
            lead["browseract_review"] = {"status": "failed", "error": type(exc).__name__}
            print(f"[browseract] review failed: {type(exc).__name__}", flush=True)
            reviewed += 1
    print(f"[browseract] reviewed {reviewed} lead(s)", flush=True)
    return leads