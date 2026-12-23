"""Offline runtime probe for the bounded enrichment helper.

This module uses only in-memory synthetic leads and local sleep calls. It does
not invoke collectors, databases, browser automation, notifications, or apply
channels.
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from worker import _enrich_with_progress


def _synthetic_enricher(lead):
    """Simulate enrichment latency without performing any I/O."""
    time.sleep(lead["probe_delay_seconds"])
    return {
        "id": lead["id"],
        "source": "synthetic",
        "title": lead["title"],
        "url": lead["url"],
        "description": "synthetic enrichment result",
        "enriched": True,
    }


def run_probe(deadline_seconds=0.15):
    leads = [
        {
            "id": "fast",
            "source": "synthetic",
            "title": "Synthetic fast lead",
            "url": "https://example.invalid/jobs/fast",
            "probe_delay_seconds": 0.01,
        },
        {
            "id": "slow",
            "source": "synthetic",
            "title": "Synthetic slow lead",
            "url": "https://example.invalid/jobs/slow",
            "probe_delay_seconds": 0.60,
        },
    ]

    results = _enrich_with_progress(
        leads,
        _synthetic_enricher,
        stage="offline-runtime-probe",
        max_workers=2,
        deadline_seconds=deadline_seconds,
    )

    completed_ids = [
        item["id"] for item in results if item.get("enriched") is True
    ]
    timed_out_ids = [
        item["id"]
        for item in results
        if item.get("enrichment_error") == "enrichment_deadline_exceeded"
    ]
    preserved_originals = all(
        result.get("url") == original["url"]
        and result.get("title") == original["title"]
        for original, result in zip(leads, results)
    )

    return {
        "status": (
            "passed"
            if completed_ids == ["fast"]
            and timed_out_ids == ["slow"]
            and preserved_originals
            else "failed"
        ),
        "input_count": len(leads),
        "completed_ids": completed_ids,
        "timed_out_ids": timed_out_ids,
        "preserved_originals": preserved_originals,
        "external_io": "disabled",
        "applications_sent": 0,
        "notifications_sent": 0,
    }


if __name__ == "__main__":
    report = run_probe()
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    raise SystemExit(0 if report["status"] == "passed" else 1)
