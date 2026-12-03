"""Per-user viaSocket webhook flows for fixed Gmail and Telegram actions."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from viasocket_http import (
    API_BASE, RUN_BASE, USER_AGENT, embed_token, set_flow_status,
    _db_execute, get_connection, is_configured,
)

ACTION_DEFINITIONS = {
    ("gmail", "Search_Email_Messages"): {
        "version": "v23", "action_id": "rowr1h03w5cx",
        "stepname": "search_emails", "function_name": "searchEmailMessages",
        "title": "JAA Gmail Search",
    },
    ("gmail", "Send_Email"): {
        "version": "v57", "action_id": "rowogelpy0h6",
        "stepname": "send_email", "function_name": "sendEmail",
        "title": "JAA Gmail Send",
    },
    ("telegram", "Send_Message"): {
        "version": "v33", "action_id": "rowg5vf64",
        "stepname": "send_message", "function_name": "sendMessage",
        "title": "JAA Telegram Send",
    },
}


class ViaSocketFlowError(RuntimeError):
    pass


def _flow_key() -> str:
    value = os.getenv("VIASOCKET_FLOW_KEY", "").strip()
    if len(value) < 32:
        raise ViaSocketFlowError("Server-side flow key is not configured")
    return value


def _automation_token(user_id: str) -> str:
    response = requests.get(
        f"{API_BASE}/users/register",
        headers={
            "Authorization": embed_token(user_id),
            "User-Agent": USER_AGENT,
            **({"Origin": os.getenv("VIASOCKET_ORIGIN", "").strip()}
               if os.getenv("VIASOCKET_ORIGIN", "").strip() else {}),
        },
        timeout=20,
    )
    try:
        payload = response.json()
    except ValueError:
        raise ViaSocketFlowError(f"viaSocket user registration failed (HTTP {response.status_code})")
    if not response.ok:
        raise ViaSocketFlowError(str(payload.get("message") or "viaSocket user registration failed")[:200])
    token = (payload.get("data") or {}).get("token")
    if not token:
        raise ViaSocketFlowError("viaSocket did not return an automation token")
    return token


def _flow_api(token: str, method: str, path: str, body: dict | None = None):
    response = requests.request(
        method, API_BASE + path,
        headers={"Content-Type": "application/json", "proxy_auth_token": token,
                 "User-Agent": USER_AGENT},
        json=body, timeout=60,
    )
    try:
        payload = response.json()
    except ValueError:
        raise ViaSocketFlowError(f"viaSocket flow request failed (HTTP {response.status_code})")
    if not response.ok:
        raise ViaSocketFlowError(str(payload.get("message") or
                                     f"viaSocket flow request failed (HTTP {response.status_code})")[:240])
    return payload.get("data", payload)


def init_flow_storage() -> None:
    _db_execute("""CREATE TABLE IF NOT EXISTS viasocket_flows (
        user_id TEXT NOT NULL,
        app_slug TEXT NOT NULL,
        action_key TEXT NOT NULL,
        auth_id TEXT NOT NULL,
        script_id TEXT NOT NULL,
        webhook_url TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, app_slug, action_key)
    )""")


def get_flow_record(user_id: str, slug: str, action_key: str) -> dict | None:
    init_flow_storage()
    rows = _db_execute(
        "SELECT user_id,app_slug,action_key,auth_id,script_id,webhook_url,status "
        "FROM viasocket_flows WHERE user_id=? AND app_slug=? AND action_key=?",
        (user_id, slug, action_key), fetch=True,
    )
    if not rows:
        return None
    return dict(zip(("user_id", "app_slug", "action_key", "auth_id", "script_id", "webhook_url", "status"), rows[0]))


def _save_flow_record(user_id: str, slug: str, action_key: str, auth_id: str,
                      script_id: str, webhook_url: str, status: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    _db_execute(
        """INSERT INTO viasocket_flows
           (user_id,app_slug,action_key,auth_id,script_id,webhook_url,status,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?)
           ON CONFLICT(user_id,app_slug,action_key) DO UPDATE SET
             auth_id=excluded.auth_id,script_id=excluded.script_id,
             webhook_url=excluded.webhook_url,status=excluded.status,updated_at=excluded.updated_at""",
        (user_id, slug, action_key, auth_id, script_id, webhook_url, status, now, now),
    )


def ensure_action_flow(user_id: str, slug: str, action_key: str, auth_id: str) -> dict:
    if not is_configured():
        raise ViaSocketFlowError("viaSocket product keys are not configured")
    if (slug, action_key) not in ACTION_DEFINITIONS:
        raise ViaSocketFlowError("Unsupported viaSocket action")
    if not get_connection(user_id, slug) or get_connection(user_id, slug)["auth_id"] != auth_id:
        raise ViaSocketFlowError("Connection does not belong to this product owner")
    existing = get_flow_record(user_id, slug, action_key)
    if existing and existing["auth_id"] != auth_id:
        raise ViaSocketFlowError("Existing action flow belongs to a different connection; disconnect it first")
    definition = ACTION_DEFINITIONS[(slug, action_key)]
    token = _automation_token(user_id)
    if existing:
        script_id = existing["script_id"]
        if existing["webhook_url"] != "pending":
            return existing
    else:
        script_id = _flow_api(token, "POST", "/automations", {
            "title": definition["title"],
            "description": f"Job Auto Apply: {slug} {action_key} for the owner connection.",
        }).get("script_id")
        if not script_id:
            raise ViaSocketFlowError("viaSocket did not return a flow id")
        # Persist the new id immediately so a later retry can finish this flow rather than duplicate it.
        _save_flow_record(user_id, slug, action_key, auth_id, script_id, "pending", "draft")

    # A webhook trigger is inert until its steps are saved.
    _flow_api(token, "POST", f"/automations/{script_id}/trigger", {"triggerType": "webhook"})
    key_literal = json.dumps(_flow_key())
    function_name = definition["function_name"]
    step_code = (
        f"if (context?.req?.headers?.['x-flow-key'] !== {key_literal}) "
        "throw new Error('Unauthorized flow call');\n"
        "const inputData = context?.req?.body?.inputData || {};\n"
        f"return await {function_name}({{ inputData }});"
    )
    _flow_api(token, "POST", f"/automations/{script_id}/steps", {
        "steps": [{
            "stepname": definition["stepname"],
            "code": step_code,
            "service_action_functions": [{
                "name": function_name,
                "auth_id": auth_id,
                "action_id": definition["action_id"],
            }],
        }],
    })
    flow = _flow_api(token, "GET", f"/automations/{script_id}")
    webhook_url = flow.get("webhook_url_of_flow") if isinstance(flow, dict) else None
    parsed = urlparse(str(webhook_url or ""))
    if parsed.scheme != "https" or parsed.netloc != "flow.sokt.io" or not parsed.path.startswith("/func/"):
        raise ViaSocketFlowError("viaSocket returned an unexpected webhook address")
    set_flow_status(user_id, script_id, 2)
    _save_flow_record(user_id, slug, action_key, auth_id, script_id, webhook_url, "paused")
    return get_flow_record(user_id, slug, action_key)


def run_action_flow(user_id: str, slug: str, action_key: str, input_data: dict) -> dict:
    record = get_flow_record(user_id, slug, action_key)
    if not record:
        raise ViaSocketFlowError("Action flow is not configured")
    if not isinstance(input_data, dict):
        raise ViaSocketFlowError("Action input must be an object")
    set_flow_status(user_id, record["script_id"], 1)
    response = requests.post(
        record["webhook_url"],
        headers={"Content-Type": "application/json", "X-Flow-Key": _flow_key(),
                 "User-Agent": USER_AGENT},
        json={"inputData": input_data},
        timeout=60,
    )
    try:
        payload = response.json()
    except ValueError:
        raise ViaSocketFlowError(f"viaSocket flow run failed (HTTP {response.status_code})")
    result_data = payload.get("data") if isinstance(payload, dict) and "data" in payload else payload
    step_failed = isinstance(result_data, dict) and (
        result_data.get("success") is False or "error" in result_data
    )
    if not response.ok or step_failed or (isinstance(payload, dict) and payload.get("success") is False):
        try:
            set_flow_status(user_id, record["script_id"], 2)
        except Exception:
            pass
        message = payload.get("message") if isinstance(payload, dict) else None
        raise ViaSocketFlowError(str(message or f"viaSocket flow run failed (HTTP {response.status_code})")[:240])
    _db_execute(
        "UPDATE viasocket_flows SET status=?,updated_at=? WHERE user_id=? AND app_slug=? AND action_key=?",
        ("active", datetime.now(timezone.utc).isoformat(), user_id, slug, action_key),
    )
    return payload if isinstance(payload, dict) else {"result": payload}


def pause_action_flow(user_id: str, slug: str, action_key: str) -> None:
    record = get_flow_record(user_id, slug, action_key)
    if not record:
        return
    set_flow_status(user_id, record["script_id"], 2)
    _db_execute(
        "UPDATE viasocket_flows SET status=?,updated_at=? WHERE user_id=? AND app_slug=? AND action_key=?",
        ("paused", datetime.now(timezone.utc).isoformat(), user_id, slug, action_key),
    )


def pause_flows_for_connection(user_id: str, slug: str) -> None:
    for action_slug, action_key in ACTION_DEFINITIONS:
        if action_slug == slug:
            pause_action_flow(user_id, slug, action_key)


def send_viasocket_telegram(text: str) -> dict:
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not chat:
        raise ViaSocketFlowError("Telegram destination is not configured")
    return run_action_flow(
        OWNER_USER_ID, "telegram", "Send_Message",
        {"chat": chat, "message_type": "text",
         "text_message": {"text": str(text)[:3900]}},
    )


def send_viasocket_email(to: str, subject: str, message_body: str) -> dict:
    if os.getenv("AUTO_SEND_EMAIL", "0").strip() != "1":
        raise ViaSocketFlowError("Email sending is disabled")
    sender = __import__("viasocket_http").get_setting(OWNER_USER_ID, "gmail_from")
    if not sender:
        raise ViaSocketFlowError("Gmail sender has not been selected")
    return run_action_flow(
        OWNER_USER_ID, "gmail", "Send_Email",
        {"to": to, "from": sender, "subject": subject, "messageBody": message_body},
    )


def search_viasocket_application_replies(max_results: int = 50) -> list[dict]:
    result = run_action_flow(
        OWNER_USER_ID, "gmail", "Search_Email_Messages",
        {
            "search_mode": "ai",
            "ai_query": (
                "Find recent incoming replies from employers to my job or project applications. "
                "Include conversations whose subject contains 'Отклик:' or 'Application:'. "
                "Exclude my own sent messages, newsletters, promotions, and unrelated mail. "
                "Return the latest relevant employer reply in each conversation."
            ),
            "includeReplies": True,
            "pagination": {"maxResults": max(1, min(int(max_results), 100))},
        },
    )
    data = result.get("data", result) if isinstance(result, dict) else {}
    emails = data.get("emails", []) if isinstance(data, dict) else []
    return [item for item in emails if isinstance(item, dict)]


def application_reply_was_processed(message_id: str) -> bool:
    _db_execute("""CREATE TABLE IF NOT EXISTS viasocket_processed_messages (
        user_id TEXT NOT NULL,
        message_id TEXT NOT NULL,
        processed_at TEXT NOT NULL,
        PRIMARY KEY (user_id, message_id)
    )""")
    rows = _db_execute(
        "SELECT 1 FROM viasocket_processed_messages WHERE user_id=? AND message_id=?",
        (OWNER_USER_ID, str(message_id)), fetch=True,
    )
    return bool(rows)


def mark_application_reply_processed(message_id: str) -> None:
    _db_execute("""CREATE TABLE IF NOT EXISTS viasocket_processed_messages (
        user_id TEXT NOT NULL,
        message_id TEXT NOT NULL,
        processed_at TEXT NOT NULL,
        PRIMARY KEY (user_id, message_id)
    )""")
    _db_execute(
        """INSERT INTO viasocket_processed_messages(user_id,message_id,processed_at)
           VALUES(?,?,?) ON CONFLICT(user_id,message_id) DO NOTHING""",
        (OWNER_USER_ID, str(message_id), datetime.now(timezone.utc).isoformat()),
    )
