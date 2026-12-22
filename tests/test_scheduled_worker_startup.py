import pytest

import scheduled_worker


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({}, "DRY_RUN=1"),
        (
            {"DRY_RUN": "1"},
            "HUNTER_SCHEDULED_QUEUE_ENABLED=1",
        ),
        (
            {"DRY_RUN": "1", "HUNTER_SCHEDULED_QUEUE_ENABLED": "1"},
            "DATABASE_URL",
        ),
    ],
)
def test_continuous_worker_refuses_unsafe_or_incomplete_configuration(
    monkeypatch, environment, expected
):
    for key in ("DRY_RUN", "HUNTER_SCHEDULED_QUEUE_ENABLED", "DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)
    for key, value in environment.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(SystemExit, match=expected):
        scheduled_worker.main()
