import queue_store


def test_application_claim_is_atomic_and_blocks_in_flight_or_ambiguous_leads(tmp_path, monkeypatch):
    monkeypatch.setattr(queue_store, "DB_PATH", str(tmp_path / "queue.sqlite3"))
    lead = {
        "source": "hh",
        "title": "Junior React Developer",
        "url": "https://hh.ru/vacancy/987654321",
    }
    lid = queue_store.enqueue(lead)

    assert queue_store.get_state(lid) == "FOUND"
    assert queue_store.claim_for_application(lid) is True
    assert queue_store.get_state(lid) == "APPLYING"

    # A second worker cannot claim the same lead while the first is running.
    assert queue_store.claim_for_application(lid) is False

    # An ambiguous result remains blocked even though it is not a confirmed send.
    queue_store.set_state(lid, "NEEDS_CONFIRMATION")
    assert queue_store.claim_for_application(lid) is False
    assert queue_store.get_state(lid) == "NEEDS_CONFIRMATION"


def test_confirmed_submission_cannot_be_claimed_again(tmp_path, monkeypatch):
    monkeypatch.setattr(queue_store, "DB_PATH", str(tmp_path / "queue.sqlite3"))
    lid = queue_store.enqueue({
        "source": "jobicy",
        "title": "React Developer",
        "url": "https://example.com/jobs/react",
    })
    queue_store.set_state(lid, "SUBMITTED")

    assert queue_store.claim_for_application(lid) is False
    assert queue_store.get_state(lid) == "SUBMITTED"


def test_leads_requiring_human_review_cannot_be_claimed(tmp_path, monkeypatch):
    monkeypatch.setattr(queue_store, "DB_PATH", str(tmp_path / "queue.sqlite3"))
    lid = queue_store.enqueue({
        "source": "hh",
        "title": "React Developer",
        "url": "https://hh.ru/vacancy/987654322",
    })
    queue_store.set_state(lid, "NEEDS_HUMAN")

    assert queue_store.claim_for_application(lid) is False
    assert queue_store.get_state(lid) == "NEEDS_HUMAN"
