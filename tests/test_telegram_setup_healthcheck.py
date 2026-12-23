import app as hunter_app


def test_missing_telegram_credentials_are_checked_only_once(monkeypatch, capsys):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.setattr(hunter_app, "_telegram_setup_done", False)

    client = hunter_app.app.test_client()
    first = client.get("/")
    second = client.get("/")

    assert first.status_code == 200
    assert second.status_code == 200
    output = capsys.readouterr().out
    assert output.count("Telegram one-time webhook setup: checking server-side configuration") == 1
    assert output.count("Telegram one-time setup skipped:") == 1
    assert hunter_app._telegram_setup_done is True
