from browser_executor import normalize_browser_result


def test_normalizes_valid_submitted_result_and_preserves_metadata():
    result = normalize_browser_result({
        "status": "submitted",
        "reason": "browser_hh_sent",
        "verified": True,
        "attempt_id": "attempt-123",
    })
    assert result == {
        "status": "SUBMITTED",
        "reason": "browser_hh_sent",
        "verified": True,
        "attempt_id": "attempt-123",
    }


def test_unknown_status_fails_closed_instead_of_counting_as_submitted():
    result = normalize_browser_result({"status": "SUCCESS", "reason": "clicked"})
    assert result == {
        "status": "NEEDS_CONFIRMATION",
        "reason": "unknown_browser_executor_status",
        "reported_status": "SUCCESS",
    }


def test_missing_reason_fails_closed():
    result = normalize_browser_result({"status": "SUBMITTED"})
    assert result["status"] == "NEEDS_CONFIRMATION"
    assert result["reason"] == "browser_executor_reason_missing"


def test_non_mapping_result_is_failure():
    assert normalize_browser_result(None) == {
        "status": "FAILED",
        "reason": "invalid_browser_executor_result",
    }


def test_challenge_outcome_is_preserved_as_needs_human():
    result = normalize_browser_result({
        "status": "NEEDS_HUMAN",
        "reason": "security_challenge",
    })
    assert result["status"] == "NEEDS_HUMAN"
    assert result["reason"] == "security_challenge"
