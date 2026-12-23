from scripts.enrichment_deadline_probe import run_probe


def test_offline_runtime_probe_completes_fast_and_preserves_slow_lead():
    report = run_probe(deadline_seconds=0.15)

    assert report == {
        "status": "passed",
        "input_count": 2,
        "completed_ids": ["fast"],
        "timed_out_ids": ["slow"],
        "preserved_originals": True,
        "external_io": "disabled",
        "applications_sent": 0,
        "notifications_sent": 0,
    }
