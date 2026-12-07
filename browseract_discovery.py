"""BrowserAct-powered job discovery from a published, read-only workflow."""
from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlsplit

from browseract_client import BrowserActClient, BrowserActError


def _parse_jobs(output: Any) -> list[dict[str, Any]]:
    if isinstance(output, dict):
        payload = output
    elif isinstance(output, str):
        raw = output.strip()
        fence = chr(96) * 3
        if raw.startswith(fence):
            raw = raw.split("\n", 1)[-1].rsplit(fence, 1)[0].strip()
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            return []
    else:
        return []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("jobs") or payload.get("vacancies") or payload.get("results") or []
    else:
        return []
    if not isinstance(items, list):
        return []

    normalized = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        url = str(item.get("url") or item.get("job_url") or item.get("vacancy_url") or "").strip()
        parts = urlsplit(url)
        if not title or parts.scheme not in {"http", "https"} or not parts.netloc:
            continue
        lead = {
            "title": title[:300],
            "name": title[:300],
            "url": url,
            "source": "browseract",
            "site": parts.netloc.lower(),
            "description": str(item.get("description") or item.get("requirements") or "")[:12000],
            "employer": str(item.get("employer") or item.get("company") or "")[:300],
        }
        for key in ("location", "work_mode", "experience", "salary", "created_at",
                    "published_at", "apply_url", "employment", "key_skills"):
            if item.get(key) is not None:
                lead[key] = item[key]
        if not lead.get("created_at") and item.get("published_at"):
            lead["created_at"] = item["published_at"]
        normalized.append(lead)
    return normalized


def discover_with_browseract(queries: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Run bounded read-only search queries; disabled unless explicitly configured."""
    if os.getenv("BROWSERACT_DISCOVERY_ENABLED", "0").strip() != "1":
        print("[browseract-discovery] disabled: BROWSERACT_DISCOVERY_ENABLED is not 1", flush=True)
        return []
    try:
        client = BrowserActClient()
        workflow_id = os.getenv("BROWSERACT_DISCOVERY_WORKFLOW_ID", "").strip()
        if not workflow_id:
            raise BrowserActError("BROWSERACT_DISCOVERY_WORKFLOW_ID is not configured")
        max_queries = max(1, min(int(os.getenv("BROWSERACT_DISCOVERY_MAX_QUERIES", "5")), 5))
        timeout = max(10, min(int(os.getenv("BROWSERACT_TASK_TIMEOUT", "180")), 600))
    except (BrowserActError, ValueError) as exc:
        print(f"[browseract-discovery] skipped: {type(exc).__name__}", flush=True)
        return []

    discovered: list[dict[str, Any]] = []
    for _tag, query in queries[:max_queries]:
        try:
            task = client.run_task(
                workflow_id,
                [{"name": "search_query", "value": str(query)}],
                save_browser_data=False,
            )
            task_id = str(task.get("id") or "").strip()
            if not task_id:
                raise BrowserActError("BrowserAct response did not contain a task ID")
            result = client.wait_for_task(task_id, timeout=timeout)
            status = str(result.get("status") or "").lower()
            if status != "finished":
                print(f"[browseract-discovery] task ended with status={status or 'unknown'}", flush=True)
                continue
            output = result.get("output")
            output = output.get("string") if isinstance(output, dict) else output
            discovered.extend(_parse_jobs(output))
        except Exception as exc:
            print(f"[browseract-discovery] query failed: {type(exc).__name__}", flush=True)
    seen = set()
    unique = []
    for lead in discovered:
        url = lead["url"].split("#", 1)[0].rstrip("/")
        if url not in seen:
            seen.add(url)
            unique.append(lead)
    print(f"[browseract-discovery] discovered {len(unique)} unique job(s)", flush=True)
    return unique
