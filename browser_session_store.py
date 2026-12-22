"""Encrypted durable storage for browser authentication state.

Requires BROWSER_SESSION_ENCRYPTION_KEY: URL-safe base64 encoding of exactly
32 random bytes. Session payloads are encrypted with AES-256-GCM before they
reach the shared PostgreSQL/SQLite queue database. No plaintext fallback.
"""
import base64
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from queue_store import _db

_MAX_STATE_BYTES = 5 * 1024 * 1024
_DEFAULT_TTL_DAYS = 30
_MAX_TTL_DAYS = 365


class BrowserSessionStoreError(RuntimeError):
    pass


def _encryption_key():
    encoded = os.getenv("BROWSER_SESSION_ENCRYPTION_KEY", "").strip()
    if not encoded:
        return None
    try:
        # Accept both padded and unpadded URL-safe base64 (e.g. token_urlsafe(32)).
        raw = encoded.encode("ascii")
        if len(raw) % 4 == 1:
            raise ValueError("invalid base64 length")
        raw += b"=" * ((-len(raw)) % 4)
        key = base64.b64decode(raw, altchars=b"-_", validate=True)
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
                updated_at TEXT NOT NULL,
                expires_at TEXT
            )
        """)
    # Migrate existing stores without resetting records on every invocation.
    if os.getenv("DATABASE_URL", "").strip():
        with _db() as connection:
            connection.execute(
                "ALTER TABLE browser_sessions ADD COLUMN IF NOT EXISTS expires_at TEXT"
            )
    else:
        with _db() as connection:
            try:
                connection.execute("ALTER TABLE browser_sessions ADD COLUMN expires_at TEXT")
            except Exception as exc:
                if "duplicate column" not in str(exc).lower():
                    raise
    legacy_expiry = (datetime.now(timezone.utc) + timedelta(days=_ttl_days())).isoformat()
    with _db() as connection:
        connection.execute(
            "UPDATE browser_sessions SET expires_at=? WHERE expires_at IS NULL",
            (legacy_expiry,),
        )


def _ttl_days():
    raw = os.getenv("BROWSER_SESSION_TTL_DAYS", str(_DEFAULT_TTL_DAYS))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = _DEFAULT_TTL_DAYS
    return min(max(value, 1), _MAX_TTL_DAYS)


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
    now = datetime.now(timezone.utc)
    updated_at = now.isoformat()
    expires_at = (now + timedelta(days=_ttl_days())).isoformat()
    _ensure_table()
    with _db() as connection:
        connection.execute(
            """INSERT INTO browser_sessions(provider,ciphertext,updated_at,expires_at)
               VALUES(?,?,?,?)
               ON CONFLICT(provider) DO UPDATE SET
                 ciphertext=excluded.ciphertext,updated_at=excluded.updated_at,
                 expires_at=excluded.expires_at""",
            (provider, encoded, updated_at, expires_at),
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
            "SELECT ciphertext,expires_at FROM browser_sessions WHERE provider=?",
            (provider,),
        ).fetchone()
    if not row:
        return None
    try:
        expiry = datetime.fromisoformat(row[1])
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= datetime.now(timezone.utc):
            delete_browser_session(provider)
            return None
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
