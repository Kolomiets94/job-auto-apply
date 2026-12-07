from pathlib import Path


def test_only_canonical_job_hunter_workflow_has_hourly_schedule():
    workflows = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    legacy = (workflows / "hourly-auto-apply.yml").read_text(encoding="utf-8")
    canonical = (workflows / "hourly-job-hunter.yml").read_text(encoding="utf-8")

    assert "  schedule:" not in legacy
    assert "  workflow_dispatch:" in legacy
    assert 'cron: "17 3-13 * * *"' in canonical
