import base64
import sqlite3
from contextlib import contextmanager

import pytest

import browser_session_store as store


@pytest.fixture
def session_db(tmp_path, monkeypatch):
    path = tmp_path / "sessions.sqlite3"

    @contextmanager
    def connect():
        connection = sqlite3.connect(path)
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    monkeypatch.setattr(store, "_db", connect)
    monkeypatch.setenv(
        "BROWSER_SESSION_ENCRYPTION_KEY",
        base64.urlsafe_b64encode(b"k" * 32).decode("ascii"),
    )
    return path


def test_session_round_trip_is_encrypted_in_database(session_db):
    state = {
        "cookies": [{
            "name": "session",
            "value": "sensitive-cookie-value",
            "domain": ".hh.ru",
            "path": "/",
        }],
        "origins": [],
    }

    assert store.save_browser_session("hh", state) is True
    assert store.load_browser_session("hh") == state

    connection = sqlite3.connect(session_db)
    stored = connection.execute(
        "SELECT ciphertext FROM browser_sessions WHERE provider='hh'"
    ).fetchone()[0]
    connection.close()
    assert "sensitive-cookie-value" not in stored


def test_missing_encryption_key_disables_persistence(monkeypatch, session_db):
    monkeypatch.delenv("BROWSER_SESSION_ENCRYPTION_KEY")
    assert store.save_browser_session("hh", {"cookies": [], "origins": []}) is False
    assert store.load_browser_session("hh") is None


def test_wrong_encryption_key_fails_closed(session_db, monkeypatch):
    store.save_browser_session("hh", {"cookies": [], "origins": []})
    monkeypatch.setenv(
        "BROWSER_SESSION_ENCRYPTION_KEY",
        base64.urlsafe_b64encode(b"z" * 32).decode("ascii"),
    )
    with pytest.raises(store.BrowserSessionStoreError):
        store.load_browser_session("hh")


def test_unpadded_urlsafe_key_is_accepted(session_db, monkeypatch):
    monkeypatch.setenv(
        "BROWSER_SESSION_ENCRYPTION_KEY",
        base64.urlsafe_b64encode(b"u" * 32).decode("ascii").rstrip("="),
    )
    state = {"cookies": [], "origins": []}
    assert store.save_browser_session("hh", state) is True
    assert store.load_browser_session("hh") == state


def test_invalid_key_length_is_rejected(monkeypatch):
    monkeypatch.setenv(
        "BROWSER_SESSION_ENCRYPTION_KEY",
        base64.urlsafe_b64encode(b"short").decode("ascii"),
    )
    with pytest.raises(store.BrowserSessionStoreError):
        store.save_browser_session("hh", {"cookies": [], "origins": []})


def test_delete_session(session_db):
    store.save_browser_session("hh", {"cookies": [], "origins": []})
    assert store.delete_browser_session("hh") is True
    assert store.load_browser_session("hh") is None


def test_delete_session_does_not_require_decryption_key(session_db, monkeypatch):
    store.save_browser_session("hh", {"cookies": [], "origins": []})
    monkeypatch.delenv("BROWSER_SESSION_ENCRYPTION_KEY")
    assert store.delete_browser_session("hh") is True


def test_invalid_base64_characters_are_rejected(monkeypatch):
    monkeypatch.setenv("BROWSER_SESSION_ENCRYPTION_KEY", "!" * 44)
    with pytest.raises(store.BrowserSessionStoreError):
        store.save_browser_session("hh", {"cookies": [], "origins": []})


def test_expired_session_is_deleted_and_not_restored(session_db):
    store.save_browser_session("hh", {"cookies": [], "origins": []})
    connection = sqlite3.connect(session_db)
    connection.execute(
        "UPDATE browser_sessions SET expires_at='2000-01-01T00:00:00+00:00' WHERE provider='hh'"
    )
    connection.commit()
    connection.close()

    assert store.load_browser_session("hh") is None
    connection = sqlite3.connect(session_db)
    count = connection.execute(
        "SELECT COUNT(*) FROM browser_sessions WHERE provider='hh'"
    ).fetchone()[0]
    connection.close()
    assert count == 0


def test_session_ttl_is_bounded(monkeypatch):
    monkeypatch.setenv("BROWSER_SESSION_TTL_DAYS", "9999")
    assert store._ttl_days() == 365
    monkeypatch.setenv("BROWSER_SESSION_TTL_DAYS", "0")
    assert store._ttl_days() == 1
    monkeypatch.setenv("BROWSER_SESSION_TTL_DAYS", "not-a-number")
    assert store._ttl_days() == 30
