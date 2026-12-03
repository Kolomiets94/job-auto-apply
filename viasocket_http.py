"""Server-side viaSocket Apps API client for the single-owner Job Auto Apply service.

All embed tokens and app script IDs stay server-side. The browser receives only a
short-lived embed token for the Connect popup and, only for expired connections,
the auth_id needed by the reconnect popup.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import jwt
import requests

API_BASE = "https://flow-api.viasocket.com"
RUN_BASE = "https://flow.sokt.io"
PLUGS_BASE = "https://plug-service.viasocket.com"
USER_AGENT = "JobAutoApply/1.0 viaSocket-integration"
OWNER_USER_ID = os.getenv("VIASOCKET_USER_ID", "job-auto-apply-owner")

APP_CONFIG = {
    "gmail": {
        "service_id": "rowo0bqrhj5g",
        "actions": {
            "Search_Email_Messages": {"version": "v23", "action_id": "rowr1h03w5cx"},
            "Send_Email": {"version": "v57", "action_id": "rowogelpy0h6"},
        },
    },
    "telegram": {
        "service_id": "rows0luvn",
        "actions": {
            "Send_Message": {"version": "v33", "action_id": "rowg5vf64"},
        },
    },
}


class ViaSocketError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def is_configured() -> bool:
    return all(os.getenv(key, "").strip() for key in (
        "VIASOCKET_ORG_ID", "VIASOCKET_PROJECT_ID", "VIASOCKET_EMBED_SECRET"
    ))


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ViaSocketError("viaSocket is not configured")
    return value


def embed_token(user_id: str, expires_in_seconds: int | None = None) -> str:
    payload: dict[str, Any] = {
        "org_id": _required_env("VIASOCKET_ORG_ID"),
        "project_id": _required_env("VIASOCKET_PROJECT_ID"),
        "unique_identifier": str(user_id),
    }
    if expires_in_seconds:
        payload["exp"] = datetime.now(timezone.utc) + timedelta(seconds=expires_in_seconds)
    return jwt.encode(payload, _required_env("VIASOCKET_EMBED_SECRET"), algorithm="HS256")


def _request(method: str, path: str, user_id: str, body: dict | None = None) -> Any:
    response = requests.request(
        method,
        API_BASE + path,
        headers={
            "Content-Type": "application/json",
            "Authorization": embed_token(user_id),
            "User-Agent": USER_AGENT,
        },
        json=body,
        timeout=20,
    )
    try:
        payload = response.json()
    except ValueError:
        raise ViaSocketError(f"viaSocket request failed (HTTP {response.status_code})", response.status_code)
    if not response.ok or (isinstance(payload, dict) and payload.get("success") is False):
        message = payload.get("message") if isinstance(payload, dict) else None
        raise ViaSocketError(str(message or f"viaSocket request failed (HTTP {response.status_code})")[:240],
                             response.status_code)
    return payload.get("data") if isinstance(payload, dict) and "data" in payload else payload


def service_id_for(user_id: str, slug: str) -> str:
    if slug not in APP_CONFIG:
        raise ViaSocketError("Unsupported app")
    data = _request("GET", f"/embed/services/{quote(slug, safe='')}/actions", user_id)
    service_id = data.get("service_id") if isinstance(data, dict) else None
    if not service_id or service_id != APP_CONFIG[slug]["service_id"]:
        raise ViaSocketError("viaSocket app catalog did not match the verified app")
    return service_id


def list_connections(user_id: str) -> list[dict]:
    data = _request("GET", "/embed/authentications", user_id)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("connections") or data.get("authentications") or []
    return []


def list_flows(user_id: str) -> list[dict]:
    project_id = quote(_required_env("VIASOCKET_PROJECT_ID"), safe="")
    data = _request("GET", f"/projects/{project_id}/integrations", user_id)
    return (data.get("flows") or []) if isinstance(data, dict) else []


def enable_app(user_id: str, slug: str, auth_id: str) -> str:
    data = _request(
        "POST",
        f"/embed/services/{quote(slug, safe='')}/enable/{quote(auth_id, safe='')}",
        user_id,
    )
    script_id = data.get("script_id") if isinstance(data, dict) else None
    if not script_id:
        raise ViaSocketError("viaSocket did not return an enabled-app reference")
    return script_id


def find_enabled_app(user_id: str, slug: str, auth_id: str) -> str | None:
    service_id = service_id_for(user_id, slug)
    for flow in list_flows(user_id):
        if (flow.get("service_id") == service_id and flow.get("auth_id") == auth_id
                and flow.get("status") in ("active", "paused")):
            script_id = flow.get("id") or flow.get("script_id")
            if not script_id:
                continue
            if flow.get("status") == "paused":
                _request("PUT", f"/embed/updatestatus/{quote(script_id, safe='')}?status=1", user_id)
            return script_id
    return None


def run_action(script_id: str, action_key: str, input_data: dict, version: str) -> Any:
    response = requests.post(
        f"{RUN_BASE}/func/{quote(script_id, safe='')}",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        json={"action": action_key, "version": version, "inputData": input_data},
        timeout=45,
    )
    try:
        payload = response.json()
    except ValueError:
        raise ViaSocketError(f"viaSocket action failed (HTTP {response.status_code})", response.status_code)
    if not response.ok or (isinstance(payload, dict) and payload.get("success") is False):
        detail = payload.get("errorMsg", {}).get("message") if isinstance(payload, dict) else None
        raise ViaSocketError(str(detail or "viaSocket action failed")[:240], response.status_code)
    if (isinstance(payload, dict) and payload.get("message") == "Flow Queued"
            and isinstance(payload.get("flowHitId"), str) and "success" not in payload):
        raise ViaSocketError("viaSocket enabled-app flow is missing or inactive", response.status_code)
    if isinstance(payload, dict) and isinstance(payload.get("success"), bool) and "data" in payload:
        return payload["data"]
    return payload


def _db_execute(sql: str, params: tuple = (), fetch: bool = False):
    from queue_store import _db
    with _db() as connection:
        cursor = connection.execute(sql, params)
        return cursor.fetchall() if fetch else None


def init_storage() -> None:
    _db_execute("""CREATE TABLE IF NOT EXISTS viasocket_connections (
        user_id TEXT NOT NULL,
        app_slug TEXT NOT NULL,
        auth_id TEXT NOT NULL,
        service_id TEXT NOT NULL,
        script_id TEXT NOT NULL,
        connection_label TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, app_slug)
    )""")
    _db_execute("""CREATE TABLE IF NOT EXISTS viasocket_settings (
        user_id TEXT NOT NULL,
        setting_key TEXT NOT NULL,
        setting_value TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, setting_key)
    )""")


def get_connection(user_id: str, slug: str) -> dict | None:
    init_storage()
    rows = _db_execute(
        "SELECT user_id,app_slug,auth_id,service_id,script_id,connection_label "
        "FROM viasocket_connections WHERE user_id=? AND app_slug=?",
        (user_id, slug), fetch=True,
    )
    if not rows:
        return None
    row = rows[0]
    return dict(zip(("user_id", "app_slug", "auth_id", "service_id", "script_id", "connection_label"), row))


def save_connection(user_id: str, slug: str, auth_id: str, service_id: str,
                    script_id: str, connection_label: str = "") -> None:
    init_storage()
    now = datetime.now(timezone.utc).isoformat()
    _db_execute(
        """INSERT INTO viasocket_connections
           (user_id,app_slug,auth_id,service_id,script_id,connection_label,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(user_id,app_slug) DO UPDATE SET
             auth_id=excluded.auth_id, service_id=excluded.service_id,
             script_id=excluded.script_id, connection_label=excluded.connection_label,
             updated_at=excluded.updated_at""",
        (user_id, slug, auth_id, service_id, script_id, connection_label, now, now),
    )


def delete_connection_record(user_id: str, slug: str) -> None:
    _db_execute("DELETE FROM viasocket_connections WHERE user_id=? AND app_slug=?", (user_id, slug))


def get_setting(user_id: str, key: str) -> str | None:
    init_storage()
    rows = _db_execute(
        "SELECT setting_value FROM viasocket_settings WHERE user_id=? AND setting_key=?",
        (user_id, key), fetch=True,
    )
    return rows[0][0] if rows else None


def set_setting(user_id: str, key: str, value: str) -> None:
    init_storage()
    _db_execute(
        """INSERT INTO viasocket_settings(user_id,setting_key,setting_value,updated_at)
           VALUES(?,?,?,?) ON CONFLICT(user_id,setting_key) DO UPDATE SET
           setting_value=excluded.setting_value, updated_at=excluded.updated_at""",
        (user_id, key, value, datetime.now(timezone.utc).isoformat()),
    )


def list_options(user_id: str, slug: str, action_key: str, auth_id: str,
                 field_key: str, existing_fields: dict | None = None,
                 version: str | None = None) -> dict:
    data = _request(
        "POST",
        f"/embed/services/{quote(slug, safe='')}/actions/{quote(action_key, safe='')}/options",
        user_id,
        {"auth_id": auth_id, "fieldKey": field_key, "existingFields": existing_fields or {},
         **({"version": version} if version else {})},
    )
    return data if isinstance(data, dict) else {"options": []}


def revoke_connection(user_id: str, auth_id: str) -> None:
    _request("DELETE", f"/embed/authentications/revoke/{quote(auth_id, safe='')}", user_id)


def set_flow_status(user_id: str, script_id: str, status: int) -> None:
    if status not in (0, 1, 2):
        raise ValueError("Invalid flow status")
    _request("PUT", f"/embed/updatestatus/{quote(script_id, safe='')}?status={status}", user_id)


def send_telegram_notification(text: str) -> dict:
    connection = get_connection(OWNER_USER_ID, "telegram")
    chat_id = get_setting(OWNER_USER_ID, "telegram_test_chat_id")
    if not connection or not chat_id:
        raise ViaSocketError("Telegram viaSocket connection or test chat is not configured")
    result = run_action(
        connection["script_id"],
        "Send_Message",
        {"chat": chat_id, "message_type": "text", "text_message": {"text": str(text)[:3900]}},
        "v33",
    )
    return {"status": "SENT", "result": result}
