from unittest.mock import patch

from application_dispatcher import dispatch


def test_dispatcher_normalizes_unknown_browser_status_fail_closed(monkeypatch):
    monkeypatch.setenv("AUTO_APPLY_APPROVED", "1")
    with patch("application_dispatcher.application_time_allowed", return_value=True), \
         patch("application_dispatcher._send_email", return_value=None), \
         patch("application_dispatcher.dispatch_browser", return_value={
             "status": "SUCCESS",
             "reason": "submit_button_clicked",
         }):
        result = dispatch({
            "source": "remote_job_ru",
            "url": "https://remote-job.ru/vacancy/123",
        }, "draft")

    assert result["status"] == "NEEDS_CONFIRMATION"
    assert result["reason"] == "unknown_browser_executor_status"
    assert result["reported_status"] == "SUCCESS"


def test_dispatcher_keeps_human_challenge_outcome(monkeypatch):
    monkeypatch.setenv("AUTO_APPLY_APPROVED", "1")
    with patch("application_dispatcher.application_time_allowed", return_value=True), \
         patch("application_dispatcher._send_email", return_value=None), \
         patch("application_dispatcher.dispatch_browser", return_value={
             "status": "NEEDS_HUMAN",
             "reason": "security_challenge",
         }):
        result = dispatch({
            "source": "remote_job_ru",
            "url": "https://remote-job.ru/vacancy/123",
        }, "draft")

    assert result == {
        "status": "NEEDS_HUMAN",
        "reason": "security_challenge",
    }
