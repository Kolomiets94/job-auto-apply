"""Encrypted durable storage for browser authentication state.

Requires BROWSER_SESSION_ENCRYPTION_KEY: URL-safe base64 encoding of exactly
32 random bytes. Session payloads are encrypted with AES-256-GCM before they
reach the shared PostgreSQL/SQLite queue database. No plaintext fallback.
"""
import base64
import json
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from queue_store import _db

_MAX_STATE_BYTES = 5 * 1024 * 1024


class BrowserSessionStoreError(RuntimeError):
    pass


def _encryption_key():
    encoded = os.getenv("BROWSER_SESSION_ENCRYPTION_KEY", "").strip()
    if not encoded:
        return None
    try:
        key = base64.b64decode(encoded.encode("ascii"), altchars=b"-_", validate=True)
    except Exception as exc:
        raise BrowserSessionStoreError("invalid_session_encryption_key") from exc
    if len(key) != 32:
        raise BrowserSessionStoreError("invalid_session_encryption_key")
    return key


def _ensure_table():
    with _db() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS browser_sessions (
                provider TEXT PRIMARY KEY,
                ciphertext TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)


def save_browser_session(provider, state):
    """Encrypt and persist a Playwright storage-state object."""
    if not isinstance(provider, str) or not provider or len(provider) > 80:
        raise ValueError("invalid browser session provider")
    key = _encryption_key()
    if key is None:
        return False
    if not isinstance(state, dict):
        raise ValueError("browser session state must be an object")
    plaintext = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(plaintext) > _MAX_STATE_BYTES:
        raise BrowserSessionStoreError("browser_session_state_too_large")

    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, provider.encode("utf-8"))
    encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    from datetime import datetime, timezone
    updated_at = datetime.now(timezone.utc).isoformat()
    _ensure_table()
    with _db() as connection:
        connection.execute(
            """INSERT INTO browser_sessions(provider,ciphertext,updated_at)
               VALUES(?,?,?)
               ON CONFLICT(provider) DO UPDATE SET
                 ciphertext=excluded.ciphertext,updated_at=excluded.updated_at""",
            (provider, encoded, updated_at),
        )
    return True


def load_browser_session(provider):
    """Load and decrypt a session, returning None when no key/record exists."""
    if not isinstance(provider, str) or not provider or len(provider) > 80:
        raise ValueError("invalid browser session provider")
    key = _encryption_key()
    if key is None:
        return None
    _ensure_table()
    with _db() as connection:
        row = connection.execute(
            "SELECT ciphertext FROM browser_sessions WHERE provider=?",
            (provider,),
        ).fetchone()
    if not row:
        return None
    try:
        packed = base64.urlsafe_b64decode(row[0].encode("ascii"))
        if len(packed) < 12 + 16:
            raise ValueError("truncated ciphertext")
        plaintext = AESGCM(key).decrypt(packed[:12], packed[12:], provider.encode("utf-8"))
        if len(plaintext) > _MAX_STATE_BYTES:
            raise ValueError("decrypted state too large")
        state = json.loads(plaintext.decode("utf-8"))
        if not isinstance(state, dict):
            raise ValueError("session state is not an object")
        return state
    except Exception as exc:
        raise BrowserSessionStoreError("browser_session_decryption_failed") from exc


def delete_browser_session(provider):
    """Delete a stored ciphertext even when its decryption key is unavailable."""
    _ensure_table()
    with _db() as connection:
        result = connection.execute(
            "DELETE FROM browser_sessions WHERE provider=?",
            (provider,),
        )
    return result.rowcount == 1
