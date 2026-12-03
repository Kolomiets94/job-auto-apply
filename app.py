from flask import Flask, jsonify, request, redirect, session
import hmac
import os
import threading
from datetime import datetime, timezone
from main import collect
from profit_ranker import rank_leads, FREELANCE_SOURCES
from queue_store import enqueue, list_queue
from proposal_writer import make_proposal
from worker import run as run_worker

app=Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "")
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


def _authorized():
    expected = os.getenv("HUNTER_RUN_TOKEN", "").strip()
    provided = request.headers.get("Authorization", "")
    return bool(expected) and hmac.compare_digest(provided, "Bearer " + expected)


def _scheduler_authorized():
    """Verify a short-lived GitHub Actions OIDC token for the approved workflow."""
    provided = request.headers.get("Authorization", "")
    if not provided.startswith("Bearer "):
        return False
    token = provided[7:].strip()
    if not token:
        return False
    try:
        import jwt
        from jwt import PyJWKClient
        jwks = PyJWKClient("https://token.actions.githubusercontent.com/.well-known/jwks")
        signing_key = jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience="https://job-freelance-hunter.onrender.com/run/scheduled",
            issuer="https://token.actions.githubusercontent.com",
        )
        return (
            claims.get("repository") == "Kolomiets94/job-auto-apply"
            and claims.get("ref") == "refs/heads/main"
            and claims.get("workflow_ref")
                == "Kolomiets94/job-auto-apply/.github/workflows/hourly-auto-apply.yml@refs/heads/main"
            and claims.get("event_name") in ("schedule", "workflow_dispatch")
        )
    except Exception:
        app.logger.warning("Scheduled request rejected: invalid GitHub OIDC token")
        return False


@app.get("/")
def home():
    return {"service":"Job + Freelance Hunter","status":"ok",
            "jobs":"/jobs","freelance":"/freelance","queue":"/queue"}

@app.get("/jobs")
def jobs():
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    data = collect()
    data["items"] = [
        item for item in data.get("items", [])
        if str(item.get("source") or "").lower() not in FREELANCE_SOURCES
    ]
    data["count"] = len(data["items"])
    return jsonify(data)

@app.get("/freelance")
def freelance():
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    data=collect()
    leads=[x for x in data.get("items",[]) if x.get("category","").startswith("freelance") or x.get("category")=="freelance"]
    ranked=rank_leads(leads)
    for lead in ranked:
        enqueue(lead)
    return jsonify({"count":len(ranked),"items":[{**x,"proposal":make_proposal(x)} for x in ranked]})

@app.get("/queue")
def queue():
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"items":list_queue()})

@app.post("/telegram/test")
def telegram_test():
    """Send one fixed Telegram connectivity test; protected by the hunter run token."""
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401

    from telegram_notifier import is_configured, send_message

    if not is_configured():
        return jsonify({"error": "telegram_not_configured"}), 503

    try:
        result = send_message("JobAutoApplyAlerts: тестовое подключение Telegram успешно.")
        return jsonify({"status": "sent", "parts": result.get("parts", 1)}), 200
    except Exception:
        app.logger.exception("Telegram connectivity test failed")
        return jsonify({"error": "telegram_send_failed"}), 502


@app.route("/telegram/test-form", methods=["GET", "POST"])
def telegram_test_form():
    """Phone-friendly one-message test, protected by a separate Render secret."""
    if request.method == "GET":
        return """<!doctype html><html lang="ru"><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Telegram test</title><body style="font:16px sans-serif;max-width:34rem;margin:3rem auto;padding:0 1rem">
        <h2>Тест Telegram</h2><p>Введи TELEGRAM_TEST_TOKEN из Render. Пароль отправляется только в POST-запросе.</p>
        <form method="post"><input type="password" name="token" required autocomplete="off"
        placeholder="TELEGRAM_TEST_TOKEN" style="box-sizing:border-box;width:100%;padding:12px">
        <button style="margin-top:12px;padding:12px 18px">Отправить одно тестовое сообщение</button></form></body></html>"""

    expected = os.getenv("TELEGRAM_TEST_TOKEN", "").strip()
    provided = request.form.get("token", "").strip()
    if not expected or not hmac.compare_digest(provided, expected):
        return "Неверный токен или TELEGRAM_TEST_TOKEN не настроен.", 401

    from telegram_notifier import is_configured, send_message
    if not is_configured():
        return "Telegram не настроен: проверь TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID.", 503
    try:
        send_message("JobAutoApplyAlerts: тестовое подключение Telegram успешно.")
        return "Готово: тестовое сообщение отправлено в Telegram."
    except Exception:
        app.logger.exception("Telegram connectivity test failed")
        return "Не удалось отправить тест. Проверь логи Render.", 502


@app.post("/run")
def run_hunter():
    # Never allow anonymous internet requests to submit real job applications.
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    return jsonify(run_worker())


@app.post("/run/scheduled")
def run_scheduled():
    """Idempotent trigger for scheduled draft or explicitly enabled live runs."""
    if not _scheduler_authorized():
        return jsonify({"error": "unauthorized"}), 401
    dry_run = os.getenv("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    live_allowed = os.getenv("ALLOW_SCHEDULED_LIVE_APPLY", "").strip().lower() in ("1", "true", "yes")
    if not dry_run and not live_allowed:
        return jsonify({"error": "scheduled_live_apply_not_enabled"}), 409
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"error": "persistent_database_required"}), 503

    slot = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
    try:
        from queue_store import _db
        with _db() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS hunter_scheduled_runs "
                "(id TEXT PRIMARY KEY, started_at TEXT NOT NULL, "
                "completed_at TEXT, outcome TEXT)"
            )
            claim = connection.execute(
                "INSERT INTO hunter_scheduled_runs (id, started_at) "
                "VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
                (slot, datetime.now(timezone.utc).isoformat()),
            )
            claimed = claim.rowcount == 1
    except Exception:
        app.logger.exception("Could not claim scheduled run")
        return jsonify({"error": "schedule_store_unavailable"}), 503
    if not claimed:
        return jsonify({"status": "already_started", "hour_utc": slot}), 200

    def work():
        outcome = "failed"
        try:
            report = run_worker()
            stats = report.get("stats", {})
            print("[scheduled] complete", {
                key: stats.get(key) for key in
                ("found", "ranked", "drafted", "submitted", "notifications_sent")
            }, flush=True)
            outcome = "completed"
        except Exception:
            app.logger.exception("Scheduled draft run failed")
        finally:
            try:
                from queue_store import _db
                with _db() as connection:
                    connection.execute(
                        "UPDATE hunter_scheduled_runs SET completed_at=?,outcome=? WHERE id=?",
                        (datetime.now(timezone.utc).isoformat(), outcome, slot),
                    )
            except Exception:
                app.logger.exception("Could not record scheduled run outcome")

    threading.Thread(target=work, name="hunter-scheduled", daemon=True).start()
    print("[scheduled] claimed", slot, flush=True)
    return jsonify({"status": "started", "hour_utc": slot}), 202


@app.get("/health/hh-session")
def hh_session_health():
    """Read-only, token-protected HH session diagnostic; no application is submitted."""
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    from browser_apply import diagnose_hh_session
    result = diagnose_hh_session()
    response = jsonify(result)
    response.headers["Cache-Control"] = "no-store"
    return response


def _run_startup_hh_diagnostic():
    """Run a read-only HH session check after Gunicorn imports the app."""
    print("[hh-session-diagnostic] started", flush=True)
    try:
        print("[hh-session-diagnostic] importing checker", flush=True)
        from browser_apply import diagnose_hh_session
        print("[hh-session-diagnostic] checker imported; inspecting session", flush=True)
        result = diagnose_hh_session()
        # Only safe boolean/status fields are emitted; never log session material.
        app.logger.info(
            "HH session diagnostic: configured=%s valid_json=%s authenticated=%s status=%s",
            result.get("configured"), result.get("valid_json"),
            result.get("authenticated"), result.get("status"),
        )
    except Exception as exc:
        app.logger.warning("HH session diagnostic failed: %s", type(exc).__name__)


# Run independently so a slow HH response does not block service startup.
threading.Thread(target=_run_startup_hh_diagnostic, name="hh-session-diagnostic", daemon=True).start()

@app.get("/health/gmail-api")
def gmail_api_health():
    """Read-only Gmail OAuth/profile check; never sends email."""
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    from gmail_api import get_profile, is_configured
    if not is_configured():
        return jsonify({"gmail_api": "not_configured"}), 503
    try:
        return jsonify({"gmail_api": "ok", **get_profile()})
    except Exception as exc:
        app.logger.warning("Gmail API health check failed: %s", type(exc).__name__)
        return jsonify({"gmail_api": "unavailable", "reason": type(exc).__name__}), 502


@app.get("/health/db")
def database_health():
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    try:
        from queue_store import _db
        with _db() as connection:
            connection.execute("SELECT 1").fetchone()
        return jsonify({"database": "ok"})
    except Exception:
        app.logger.exception("Database health check failed")
        return jsonify({"database": "unavailable"}), 503


@app.get("/health/db/status")
def public_database_status():
    """Read-only connectivity probe; never expose credentials or database details."""
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"database": "unavailable"}), 503
    try:
        from queue_store import _db
        with _db() as connection:
            connection.execute("SELECT 1").fetchone()
        return jsonify({"database": "ok"})
    except Exception:
        app.logger.warning("Public database connectivity check failed")
        return jsonify({"database": "unavailable"}), 503



@app.get("/dashboard")
def dashboard():
    """Read-only mobile dashboard. Protected with HTTP Basic Auth over HTTPS."""
    expected = os.getenv("DASHBOARD_PASSWORD", "").strip()
    if not expected:
        return jsonify({"error": "dashboard_password_not_configured"}), 503

    auth = request.authorization
    username = os.getenv("DASHBOARD_USER", "candidate").strip()
    provided_user = auth.username if auth and auth.username else ""
    provided_password = auth.password if auth and auth.password else ""
    if not (hmac.compare_digest(provided_user, username) and
            hmac.compare_digest(provided_password, expected)):
        response = jsonify({"error": "authentication_required"})
        response.status_code = 401
        response.headers["WWW-Authenticate"] = 'Basic realm="Job Auto Apply Dashboard"'
        response.headers["Cache-Control"] = "no-store"
        return response

    import json
    from flask import render_template_string
    rows = list_queue(limit=100)
    items = []
    counts = {}
    for row in rows:
        state = str(row.get("state") or "UNKNOWN")
        counts[state] = counts.get(state, 0) + 1
        try:
            payload = json.loads(row.get("payload") or "{}")
        except (TypeError, ValueError):
            payload = {}
        url = str(row.get("url") or payload.get("url") or "")
        if not url.startswith(("https://", "http://")):
            url = ""
        items.append({
            "title": str(row.get("title") or payload.get("title") or "Без названия"),
            "source": str(row.get("source") or payload.get("source") or "—"),
            "url": url,
            "score": row.get("score") or 0,
            "state": state,
            "updated": str(row.get("updated_at") or ""),
            "location": str(payload.get("location") or payload.get("country") or "Не указано"),
            "salary": str(payload.get("salary") or payload.get("salary_text") or "Не указана"),
            "eligibility": str(payload.get("eligibility_status") or payload.get("russia_eligibility") or "Не подтверждена — нужна проверка"),
        })

    page = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Job Auto Apply — вакансии</title>
<style>
:root{color-scheme:light dark}*{box-sizing:border-box}
body{font:16px/1.45 system-ui,-apple-system,sans-serif;margin:0;padding:18px;
max-width:850px;margin-inline:auto;background:Canvas;color:CanvasText}
h1{font-size:1.35rem;margin:.2rem 0}.muted{opacity:.72;font-size:.9rem}
.stats{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0}
.stat{border:1px solid #8886;border-radius:12px;padding:8px 12px}
.card{border:1px solid #8886;border-radius:14px;padding:14px;margin:10px 0}
.card h2{font-size:1.04rem;margin:0 0 8px}
.meta{display:flex;gap:8px;flex-wrap:wrap;font-size:.9rem}
.pill{border:1px solid #8887;border-radius:99px;padding:2px 8px}
a{color:LinkText;overflow-wrap:anywhere}.line{margin:6px 0}
</style></head><body>
<h1>Job Auto Apply</h1>
<div class="line"><a href="/integrations">Подключения Gmail и Telegram</a></div>
<div class="muted">Последние {{ items|length }} записей · только просмотр, без отправки откликов</div>
<div class="stats">{% for state,count in counts.items() %}
<div class="stat"><b>{{ count }}</b><div class="muted">{{ state }}</div></div>
{% else %}<div class="muted">Очередь пока пуста</div>{% endfor %}</div>
{% for item in items %}
<article class="card"><h2>{% if item.url %}<a href="{{ item.url }}" target="_blank" rel="noopener noreferrer">{{ item.title }}</a>{% else %}{{ item.title }}{% endif %}</h2>
<div class="meta"><span class="pill">{{ item.state }}</span><span class="pill">Оценка: {{ item.score }}</span><span class="pill">{{ item.source }}</span></div>
<div class="line">🌍 {{ item.location }}</div><div class="line">💰 {{ item.salary }}</div>
<div class="line">Проверка работы из России: {{ item.eligibility }}</div>
<div class="muted">{{ item.updated }}</div></article>
{% endfor %}
</body></html>"""
    response = app.make_response(render_template_string(page, items=items, counts=counts))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _start_one_shot_from_deploy():
    """Run a requested diagnostic pass once per ID, even across worker restarts."""
    marker = os.getenv("HUNTER_ONE_SHOT_ID", "").strip()
    if not marker:
        return
    import threading
    from datetime import datetime, timezone
    try:
        from queue_store import _db
        with _db() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS hunter_one_shot_runs "
                "(id TEXT PRIMARY KEY, started_at TEXT NOT NULL)"
            )
            claim = connection.execute(
                "INSERT INTO hunter_one_shot_runs (id, started_at) "
                "VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
                (marker, datetime.now(timezone.utc).isoformat()),
            )
            claimed = claim.rowcount == 1
    except Exception:
        app.logger.exception("Could not claim one-shot hunter run")
        return
    if not claimed:
        return

    def run_in_background():
        try:
            report = run_worker()
            stats = report.get("stats", {})
            fields = ("found", "fresh_unique", "unique_checked", "ranked",
                      "job_ranked", "job_actionable", "drafted", "submitted",
                      "gmail_api_configured", "freelancehunt_token_configured",
                      "remote_job_identity_configured", "collection_errors")
            print("[one-shot] complete", {key: stats.get(key) for key in fields}, flush=True)
            drafts = [item for item in report.get("results", [])
                      if item.get("status") == "DRAFT"]
            for item in drafts[:5]:
                print("[one-shot] draft", repr({
                    key: item.get(key) for key in ("title", "source", "url", "proposal")
                }), flush=True)
        except Exception:
            app.logger.exception("One-shot hunter run failed")

    print("[one-shot] claimed", marker, flush=True)
    threading.Thread(target=run_in_background, name="hunter-one-shot", daemon=True).start()



def _start_telegram_diagnostic():
    """Send exactly one harmless connectivity test when explicitly enabled by env."""
    marker = os.getenv("TELEGRAM_DIAGNOSTIC_ID", "").strip()
    if not marker:
        return
    try:
        from queue_store import _db
        with _db() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS hunter_telegram_diagnostics "
                "(id TEXT PRIMARY KEY, started_at TEXT NOT NULL, outcome TEXT)"
            )
            claim = connection.execute(
                "INSERT INTO hunter_telegram_diagnostics (id, started_at) "
                "VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
                (marker, datetime.now(timezone.utc).isoformat()),
            )
            claimed = claim.rowcount == 1
    except Exception:
        app.logger.exception("Could not claim Telegram diagnostic")
        return
    if not claimed:
        return

    def send_test():
        outcome = "failed"
        try:
            from telegram_notifier import is_configured, send_message
            if not is_configured():
                print("[telegram-diagnostic] disabled: bot token or chat id missing", flush=True)
                outcome = "not_configured"
            else:
                send_message("JobAutoApplyAlerts: проверка подключения Telegram. Это тестовое сообщение.")
                print("[telegram-diagnostic] sent successfully", flush=True)
                outcome = "sent"
        except Exception as exc:
            # Never print exception text: request URLs may contain the bot token.
            print("[telegram-diagnostic] failed:", type(exc).__name__, flush=True)
        finally:
            try:
                from queue_store import _db
                with _db() as connection:
                    connection.execute(
                        "UPDATE hunter_telegram_diagnostics SET outcome=? WHERE id=?",
                        (outcome, marker),
                    )
            except Exception:
                app.logger.exception("Could not record Telegram diagnostic outcome")

    threading.Thread(target=send_test, name="telegram-diagnostic", daemon=True).start()
    print("[telegram-diagnostic] claimed", marker, flush=True)



def _start_gmail_reply_monitor():
    """Poll Gmail for application replies while the Render process is awake."""
    from gmail_api import is_configured as gmail_is_configured, missing_config as gmail_missing_config
    from telegram_notifier import is_configured as telegram_is_configured

    gmail_ready = gmail_is_configured()
    viasocket_gmail_enabled = os.getenv("VIASOCKET_GMAIL_SEARCH_ENABLED", "0").strip() == "1"
    if not gmail_ready and viasocket_gmail_enabled:
        try:
            from viasocket_http import OWNER_USER_ID, get_connection, is_configured as viasocket_configured
            gmail_ready = bool(viasocket_configured() and get_connection(OWNER_USER_ID, "gmail"))
        except Exception:
            gmail_ready = False
    telegram_ready = telegram_is_configured()
    print(
        "[integrations] gmail_api_configured=%s viasocket_gmail_enabled=%s telegram_configured=%s"
        % (gmail_is_configured(), viasocket_gmail_enabled, telegram_ready),
        flush=True,
    )
    if not gmail_ready:
        if viasocket_gmail_enabled:
            print("[gmail-replies] monitor disabled: viaSocket Gmail connection is missing", flush=True)
        else:
            print(
                "[gmail-replies] monitor disabled: missing Gmail settings: %s"
                % ", ".join(gmail_missing_config()),
                flush=True,
            )
    if not telegram_ready:
        print(
            "[gmail-replies] monitor disabled: Telegram bot token or chat ID is missing",
            flush=True,
        )
    if not (gmail_ready and telegram_ready):
        return

    def monitor():
        interval = max(300, int(os.getenv("GMAIL_REPLY_POLL_SECONDS", "900")))
        while True:
            try:
                from gmail_replies import main as check_gmail_replies
                result = check_gmail_replies()
                print(f"[gmail-replies] poll finished with code {result}", flush=True)
            except Exception as exc:
                print(f"[gmail-replies] monitor error: {type(exc).__name__}", flush=True)
            threading.Event().wait(interval)

    threading.Thread(target=monitor, name="gmail-reply-monitor", daemon=True).start()
    print("[gmail-replies] monitor started; polling interval is at least 5 minutes", flush=True)


_start_gmail_reply_monitor()

_start_telegram_diagnostic()

_start_one_shot_from_deploy()

@app.post("/email/test")
def email_test():
    """Send one Gmail API test only when AUTO_SEND_EMAIL is explicitly enabled."""
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    if os.getenv("AUTO_SEND_EMAIL", "0").strip() != "1":
        return jsonify({"error": "email_sending_disabled"}), 409
    from gmail_api import is_configured, send_message
    if not is_configured():
        return jsonify({"error": "gmail_api_not_configured"}), 503
    user = os.getenv("GMAIL_API_USER") or os.getenv("SMTP_USER", "")
    try:
        send_message(user, "Job AutoApply — Gmail API test", "Тест Gmail API. Не является откликом на вакансию.")
        return jsonify({"status": "accepted_by_gmail_api"}), 200
    except Exception as exc:
        app.logger.warning("Gmail API test failed: %s", type(exc).__name__)
        return jsonify({"error": "gmail_api_test_failed", "reason": type(exc).__name__}), 502





@app.get("/health/openai")
def openai_health():
    """Read-only OpenAI API connectivity check; sends no personal or job data."""
    if not _scheduler_authorized():
        return jsonify({"error": "unauthorized"}), 401

    from ai_assistant import DEFAULT_MODEL, _ask, is_configured

    if not is_configured():
        response = jsonify({"openai": "not_configured"})
        response.headers["Cache-Control"] = "no-store"
        return response, 503

    model = os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    result = _ask(
        "This is a connectivity test. Reply with exactly the two letters OK.",
        {"test": "connection"},
        max_output_tokens=32,
    )
    if result != "OK":
        response = jsonify({"openai": "request_failed", "model": model})
        response.headers["Cache-Control"] = "no-store"
        return response, 502

    response = jsonify({"openai": "ok", "model": model})
    response.headers["Cache-Control"] = "no-store"
    return response, 200


def _run_startup_openai_diagnostic():
    """Make one minimal, data-free OpenAI request on Render startup and log only its outcome."""
    from ai_assistant import DEFAULT_MODEL, _ask, is_configured

    model = os.getenv("OPENAI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    if not is_configured():
        print("[openai-diagnostic] not_configured", flush=True)
        return
    try:
        result = _ask(
            "This is a connectivity test. Reply with exactly the two letters OK.",
            {"test": "connection"},
            max_output_tokens=32,
        )
        if result == "OK":
            print("[openai-diagnostic] ok model=%s" % model, flush=True)
        else:
            # _ask intentionally hides API response details to avoid leaking request data.
            print("[openai-diagnostic] request_failed model=%s" % model, flush=True)
    except Exception as exc:
        # Never log exception text, request headers, or credentials.
        print("[openai-diagnostic] failed error=%s" % type(exc).__name__, flush=True)


# OpenAI connectivity is checked on demand via the protected /health/openai
# endpoint. Avoid spending API quota on every Render worker restart.


# viaSocket integrations: one stable owner identity for this single-user service.
# The dashboard's existing HTTPS Basic Auth protects these routes and the Connect page.
def _viasocket_owner_authorized():
    expected = os.getenv("DASHBOARD_PASSWORD", "").strip()
    auth = request.authorization
    username = os.getenv("DASHBOARD_USER", "candidate").strip()
    provided_user = auth.username if auth and auth.username else ""
    provided_password = auth.password if auth and auth.password else ""
    origin = request.headers.get("Origin", "").rstrip("/")
    expected_origin = request.host_url.rstrip("/")
    if request.method not in ("GET", "HEAD") and origin and not hmac.compare_digest(origin, expected_origin):
        return False
    return bool(expected) and hmac.compare_digest(provided_user, username) and hmac.compare_digest(provided_password, expected)


def _viasocket_owner_id():
    from viasocket_http import OWNER_USER_ID
    return OWNER_USER_ID


@app.get("/integrations")
def viasocket_integrations_page():
    if not _viasocket_owner_authorized():
        response = jsonify({"error": "authentication_required"})
        response.status_code = 401
        response.headers["WWW-Authenticate"] = 'Basic realm="Job Auto Apply Integrations"'
        response.headers["Cache-Control"] = "no-store"
        return response
    from flask import Response
    page = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Job Auto Apply — подключения</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;max-width:760px;margin:32px auto;padding:0 16px;color:CanvasText;background:Canvas}
section{border:1px solid #8886;border-radius:14px;padding:18px;margin:14px 0}
button,select{font:inherit;padding:10px 14px;border-radius:9px;border:1px solid #8888}
button{cursor:pointer;margin:6px 6px 6px 0}select{max-width:100%;min-width:260px}
small,.muted{opacity:.7}#status{white-space:pre-wrap}.ok{color:green}.error{color:#b33}
</style></head><body>
<h1>Подключения Job Auto Apply</h1>
<p class="muted">Подключения принадлежат твоим аккаунтам. Доступ защищён паролем панели.</p>
<section><h2>Gmail</h2><p id="gmail-state">Проверяю подключение…</p>
<button id="gmail-connect" disabled>Подключить Gmail</button><button id="gmail-disconnect" hidden>Отключить Gmail</button>
<p><label for="gmail-from">Адрес отправителя для писем работодателям</label></p>
<select id="gmail-from" disabled><option value="">Сначала подключи Gmail</option></select>
<button id="gmail-save-from" disabled>Сохранить отправителя</button>
<p><button id="gmail-test" disabled>Проверить поиск писем</button>
<button id="gmail-test-send" disabled>Отправить тест на свой адрес</button></p>
<p><small>Проверка поиска ничего не отправляет. Проверка отправки адресуется только на почтовый адрес владельца, заданный в настройках сервиса.</small></p></section>
<section><h2>Telegram</h2><p id="telegram-state">Проверяю подключение…</p>
<button id="telegram-connect" disabled>Подключить Telegram</button><button id="telegram-disconnect" hidden>Отключить Telegram</button>
<p><button id="telegram-test" disabled>Отправить одно тестовое сообщение в настроенный личный чат</button></p>
<p><small>Для теста используется существующий TELEGRAM_CHAT_ID из настроек сервиса. Внешним адресатам тест не отправляется.</small></p></section>
<p id="status" role="status"></p>
<script src="https://flow.viasocket.com/connect.js"></script>
<script>
const statusNode=document.getElementById('status');
let token=null, serviceIds={}, connections={};
function say(message,kind=''){statusNode.className=kind;statusNode.textContent=message;}
async function api(url,options={}){const r=await fetch(url,{credentials:'same-origin',headers:{'Content-Type':'application/json',...(options.headers||{})},...options});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||('HTTP '+r.status));return d;}
async function refreshEmbedToken(){const auth=await api('/api/viasocket/token?apps=gmail,telegram');token=auth.token;serviceIds=auth.serviceIds;}
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')refreshEmbedToken().catch(e=>say('Не удалось обновить токен подключения: '+e.message,'error'));});
async function loadSender(){
  const select=document.getElementById('gmail-from');
  const data=await api('/api/viasocket/options/gmail/from');
  select.innerHTML='<option value="">Выбери отправителя Gmail</option>';
  for(const item of data.options||[]){const o=document.createElement('option');o.value=item.value;o.textContent=item.label;select.appendChild(o);}
  if(data.selected)select.value=data.selected;
  select.disabled=!(data.options||[]).length;
  document.getElementById('gmail-save-from').disabled=!(data.options||[]).length;
  document.getElementById('gmail-test-send').disabled=!data.selected;
}
async function refresh(){
  try{
    await api('/api/viasocket/verify');
    const [auth,items]=await Promise.all([api('/api/viasocket/token?apps=gmail,telegram'),api('/api/viasocket/connections')]);
    token=auth.token;serviceIds=auth.serviceIds;connections=items.connections||{};
    try{await api('/api/viasocket/setup',{method:'POST',body:'{}'});}catch(e){say('Подключения сохранены; настройка сценариев ожидает завершения: '+e.message,'error');}
    for(const slug of ['gmail','telegram']){
      const item=connections[slug];const state=document.getElementById(slug+'-state');
      const connect=document.getElementById(slug+'-connect');
      const disconnect=document.getElementById(slug+'-disconnect');
      const test=document.getElementById(slug+'-test');
      if(item&&item.connected&&!item.expired){state.textContent='Подключено: '+(item.label||slug);connect.textContent='Подключено';connect.disabled=true;disconnect.hidden=false;test.disabled=false;}
      else if(item&&item.expired){state.textContent='Нужно переподключить: '+(item.label||slug);connect.textContent='Переподключить';connect.disabled=false;disconnect.hidden=false;test.disabled=true;}
      else{state.textContent='Не подключено';connect.disabled=false;disconnect.hidden=true;test.disabled=true;}
    }
    document.getElementById('telegram-test').disabled=!(connections.telegram&&connections.telegram.connected&&!connections.telegram.expired);
    if(connections.gmail&&connections.gmail.connected&&!connections.gmail.expired){
      try{await loadSender();}catch(e){say('Не удалось загрузить список адресов отправителя: '+e.message,'error');}
    }else{document.getElementById('gmail-from').disabled=true;document.getElementById('gmail-save-from').disabled=true;document.getElementById('gmail-test-send').disabled=true;}
  }catch(e){say('Подключение viaSocket пока не настроено: '+e.message,'error');for(const id of ['gmail-connect','telegram-connect'])document.getElementById(id).disabled=true;}
}
function connect(slug){
  if(!token||!serviceIds[slug]){say('Не удалось подготовить окно подключения. Обнови страницу.','error');return;}
  const existing=connections[slug];
  const actionIds=slug==='gmail'?['rowr1h03w5cx','rowogelpy0h6']:['rowg5vf64'];
  openViasocketConnection(token,serviceIds[slug],{
    filteredActions:actionIds,skipActionSelection:true,
    ...(existing&&existing.expired&&existing.reconnectAuthId?{authId:existing.reconnectAuthId}:{}),
    onSuccess:async({data})=>{try{await api('/api/viasocket/connected',{method:'POST',body:JSON.stringify({app:slug,authId:data.id})});say(slug+' подключён.','ok');await refresh();}catch(e){say('Подключение не сохранено: '+e.message,'error');}},
    onError:({error})=>say(error?.message||'Ошибка подключения','error')
  });
}
document.getElementById('gmail-connect').onclick=()=>connect('gmail');
document.getElementById('telegram-connect').onclick=()=>connect('telegram');
document.getElementById('gmail-save-from').onclick=async()=>{const value=document.getElementById('gmail-from').value;if(!value){say('Выбери адрес отправителя.','error');return;}try{await api('/api/viasocket/settings/gmail-from',{method:'POST',body:JSON.stringify({value})});say('Адрес отправителя сохранён.','ok');document.getElementById('gmail-test-send').disabled=false;}catch(e){say('Не удалось сохранить адрес: '+e.message,'error');}};
document.getElementById('gmail-test').onclick=async()=>{try{say('Проверяю поиск в Gmail…');const r=await api('/api/viasocket/test/gmail',{method:'POST',body:'{}'});say('Поиск Gmail работает. Найдено писем: '+r.totalResults,'ok');}catch(e){say('Проверка Gmail не прошла: '+e.message,'error');}};
document.getElementById('gmail-test-send').onclick=async()=>{if(!confirm('Отправить одно тестовое письмо на собственный адрес владельца, заданный в настройках сервиса?'))return;try{say('Отправляю тестовое письмо на собственный адрес…');await api('/api/viasocket/test/gmail-send',{method:'POST',body:'{}'});say('Тестовое письмо отправлено на собственный адрес.','ok');}catch(e){say('Проверка отправки Gmail не прошла: '+e.message,'error');}};
document.getElementById('telegram-test').onclick=async()=>{if(!confirm('Отправить одно тестовое сообщение в уже настроенный личный Telegram-чат?'))return;try{say('Отправляю одно тестовое сообщение…');await api('/api/viasocket/test/telegram',{method:'POST',body:'{}'});say('Тестовое сообщение отправлено.','ok');}catch(e){say('Проверка Telegram не прошла: '+e.message,'error');}};
for(const slug of ['gmail','telegram'])document.getElementById(slug+'-disconnect').onclick=async()=>{if(!confirm('Отключить '+slug+' и приостановить связанные действия?'))return;try{await api('/api/viasocket/disconnect/'+slug,{method:'POST',body:'{}'});say(slug+' отключён.','ok');await refresh();}catch(e){say('Не удалось отключить '+slug+': '+e.message,'error');}};
refresh().catch(e=>say('Не удалось загрузить подключения: '+e.message,'error'));
</script></body></html>"""
    response = Response(page, mimetype="text/html")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/api/viasocket/verify")
def viasocket_verify_product_keys():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import list_connections, is_configured
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    try:
        # Official setup smoke test: verify the embed secret and ids before showing Connect controls.
        connections = list_connections("apps-api-test-user")
        return jsonify({"status": "ok", "test_user_connections": len(connections)}), 200
    except Exception as exc:
        app.logger.warning("viaSocket product-key verification failed: %s", type(exc).__name__)
        return jsonify({"error": "viasocket_credentials_invalid_or_host_blocked"}), 502


@app.get("/api/viasocket/token")
def viasocket_embed_token():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import APP_CONFIG, embed_token, service_id_for, is_configured
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    slugs = [s for s in request.args.get("apps", "").split(",") if s in APP_CONFIG]
    try:
        user_id = _viasocket_owner_id()
        services = {slug: service_id_for(user_id, slug) for slug in slugs}
        return jsonify({"token": embed_token(user_id, 3600), "serviceIds": services})
    except Exception as exc:
        app.logger.warning("viaSocket token endpoint failed: %s", type(exc).__name__)
        return jsonify({"error": "viasocket_unavailable"}), 502


@app.get("/api/viasocket/connections")
def viasocket_connections_status():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import APP_CONFIG, get_connection, list_connections, get_setting, is_configured
    from viasocket_automations import get_flow_record
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    try:
        user_id = _viasocket_owner_id()
        live = list_connections(user_id)
        result = {}
        for slug, config in APP_CONFIG.items():
            stored = get_connection(user_id, slug)
            if not stored:
                result[slug] = {"connected": False, "expired": False}
                continue
            current = next((x for x in live if x.get("identifier") == stored["auth_id"]
                            and x.get("service_id") == config["service_id"]), None)
            expired = bool(current and current.get("isExpired"))
            item = {"connected": bool(current), "expired": expired,
                    "label": stored.get("connection_label") or slug}
            if expired:
                item["reconnectAuthId"] = stored["auth_id"]
            if slug == "gmail":
                item["sender"] = get_setting(user_id, "gmail_from") or ""
                item["searchFlow"] = bool(get_flow_record(user_id, "gmail", "Search_Email_Messages"))
                item["sendFlow"] = bool(get_flow_record(user_id, "gmail", "Send_Email"))
            if slug == "telegram":
                item["sendFlow"] = bool(get_flow_record(user_id, "telegram", "Send_Message"))
            result[slug] = item
        return jsonify({"connections": result})
    except Exception as exc:
        app.logger.warning("viaSocket connection status failed: %s", type(exc).__name__)
        return jsonify({"error": "viasocket_unavailable"}), 502


@app.post("/api/viasocket/connected")
def viasocket_save_connected():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import (APP_CONFIG, get_connection, list_connections, save_connection,
                                service_id_for, is_configured)
    from viasocket_automations import ensure_action_flow
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    body = request.get_json(silent=True) or {}
    slug = str(body.get("app") or "")
    auth_id = str(body.get("authId") or "")
    if slug not in APP_CONFIG or not auth_id or len(auth_id) > 512:
        return jsonify({"error": "invalid_connection"}), 400
    try:
        user_id = _viasocket_owner_id()
        service_id = service_id_for(user_id, slug)
        live = list_connections(user_id)
        connection = next((x for x in live if x.get("identifier") == auth_id
                           and x.get("service_id") == service_id and not x.get("isExpired")), None)
        if not connection:
            return jsonify({"error": "connection_not_verified"}), 403
        previous = get_connection(user_id, slug)
        if previous and previous["auth_id"] != auth_id:
            return jsonify({"error": "disconnect_existing_account_first"}), 409
        label = connection.get("connection_label") or ""
        if isinstance(label, (dict, list)):
            import json
            label = json.dumps(label, ensure_ascii=False)
        save_connection(user_id, slug, auth_id, service_id, "", str(label)[:500])
        if slug == "gmail":
            ensure_action_flow(user_id, slug, "Search_Email_Messages", auth_id)
        else:
            ensure_action_flow(user_id, slug, "Send_Message", auth_id)
        return jsonify({"status": "connected", "app": slug}), 200
    except Exception as exc:
        app.logger.warning("viaSocket connection save failed: %s", type(exc).__name__)
        return jsonify({"error": "connection_save_or_flow_setup_failed"}), 502


@app.post("/api/viasocket/setup")
def viasocket_setup_action_flows():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import APP_CONFIG, get_connection, get_setting, list_connections, is_configured
    from viasocket_automations import ensure_action_flow
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    try:
        user_id = _viasocket_owner_id()
        live = list_connections(user_id)
        ready = {}
        for slug, action_key in (("gmail", "Search_Email_Messages"), ("telegram", "Send_Message")):
            record = get_connection(user_id, slug)
            if not record:
                ready[slug] = "not_connected"
                continue
            current = next((x for x in live if x.get("identifier") == record["auth_id"]
                            and x.get("service_id") == APP_CONFIG[slug]["service_id"]
                            and not x.get("isExpired")), None)
            if not current:
                ready[slug] = "reconnect_required"
                continue
            ensure_action_flow(user_id, slug, action_key, record["auth_id"])
            ready[slug] = "ready"
        gmail = get_connection(user_id, "gmail")
        if gmail and get_setting(user_id, "gmail_from"):
            ensure_action_flow(user_id, "gmail", "Send_Email", gmail["auth_id"])
            ready["gmail_send"] = "ready"
        return jsonify({"flows": ready}), 200
    except Exception as exc:
        app.logger.warning("viaSocket flow setup failed: %s", type(exc).__name__)
        return jsonify({"error": "flow_setup_pending"}), 502


@app.get("/api/viasocket/options/gmail/from")
def viasocket_gmail_sender_options():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import get_connection, get_setting, list_options, is_configured
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    try:
        record = get_connection(_viasocket_owner_id(), "gmail")
        if not record:
            return jsonify({"error": "gmail_not_connected"}), 409
        data = list_options(_viasocket_owner_id(), "gmail", "Send_Email", record["auth_id"],
                            "from", {}, "v57")
        return jsonify({"options": data.get("options", []),
                        "selected": get_setting(_viasocket_owner_id(), "gmail_from") or ""})
    except Exception as exc:
        app.logger.warning("viaSocket Gmail sender options failed: %s", type(exc).__name__)
        return jsonify({"error": "gmail_sender_options_unavailable"}), 502


@app.post("/api/viasocket/settings/gmail-from")
def viasocket_save_gmail_sender():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import get_connection, list_options, set_setting, is_configured
    from viasocket_automations import ensure_action_flow
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    value = str((request.get_json(silent=True) or {}).get("value") or "").strip()
    try:
        user_id = _viasocket_owner_id()
        record = get_connection(user_id, "gmail")
        if not record:
            return jsonify({"error": "gmail_not_connected"}), 409
        data = list_options(user_id, "gmail", "Send_Email", record["auth_id"], "from", {}, "v57")
        if not any(str(option.get("value")) == value for option in data.get("options", [])):
            return jsonify({"error": "sender_must_be_selected_from_gmail_options"}), 400
        set_setting(user_id, "gmail_from", value)
        ensure_action_flow(user_id, "gmail", "Send_Email", record["auth_id"])
        return jsonify({"status": "saved"}), 200
    except Exception as exc:
        app.logger.warning("viaSocket Gmail sender save failed: %s", type(exc).__name__)
        return jsonify({"error": "gmail_sender_save_failed"}), 502


@app.post("/api/viasocket/disconnect/<slug>")
def viasocket_disconnect(slug):
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_http import (APP_CONFIG, get_connection, list_flows, revoke_connection,
                                set_flow_status, delete_connection_record, is_configured, _db_execute)
    from viasocket_automations import pause_flows_for_connection
    if slug not in APP_CONFIG:
        return jsonify({"error": "unsupported_app"}), 404
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    try:
        user_id = _viasocket_owner_id()
        record = get_connection(user_id, slug)
        if not record:
            return jsonify({"status": "not_connected"}), 200
        pause_flows_for_connection(user_id, slug)
        for flow in list_flows(user_id):
            if flow.get("auth_id") == record["auth_id"] and flow.get("status") == "active":
                script_id = flow.get("id") or flow.get("script_id")
                if script_id:
                    set_flow_status(user_id, script_id, 2)
        revoke_connection(user_id, record["auth_id"])
        _db_execute("DELETE FROM viasocket_flows WHERE user_id=? AND app_slug=?", (user_id, slug))
        delete_connection_record(user_id, slug)
        return jsonify({"status": "disconnected"}), 200
    except Exception as exc:
        app.logger.warning("viaSocket disconnect failed: %s", type(exc).__name__)
        return jsonify({"error": "disconnect_failed"}), 502


@app.post("/api/viasocket/test/gmail")
def viasocket_test_gmail():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_automations import run_action_flow
    from viasocket_http import is_configured
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    try:
        result = run_action_flow(
            _viasocket_owner_id(), "gmail", "Search_Email_Messages",
            {"search_mode": "manual", "query": ["subject"],
             "searchFields": {"subject": "Job Auto Apply"},
             "includeReplies": True, "pagination": {"maxResults": 5}},
        )
        data = result.get("data", result) if isinstance(result, dict) else {}
        count = data.get("totalResults", 0) if isinstance(data, dict) else 0
        return jsonify({"status": "ok", "totalResults": int(count or 0)}), 200
    except Exception as exc:
        app.logger.warning("viaSocket Gmail test failed: %s", type(exc).__name__)
        return jsonify({"error": "gmail_test_failed"}), 502


@app.post("/api/viasocket/test/gmail-send")
def viasocket_test_gmail_send():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_automations import run_action_flow
    from viasocket_http import get_setting, is_configured
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    owner_email = (os.getenv("GMAIL_API_USER") or os.getenv("SMTP_USER") or "").strip()
    sender = get_setting(_viasocket_owner_id(), "gmail_from")
    if not owner_email or not sender:
        return jsonify({"error": "owner_mailbox_or_sender_not_configured"}), 409
    try:
        run_action_flow(
            _viasocket_owner_id(), "gmail", "Send_Email",
            {"to": owner_email, "from": sender,
             "subject": "Job Auto Apply — viaSocket test",
             "messageBody": "Тестовое письмо подключения viaSocket Gmail. Это не отклик на вакансию."},
        )
        return jsonify({"status": "sent_to_owner"}), 200
    except Exception as exc:
        app.logger.warning("viaSocket Gmail send test failed: %s", type(exc).__name__)
        return jsonify({"error": "gmail_send_test_failed"}), 502


@app.post("/api/viasocket/test/telegram")
def viasocket_test_telegram():
    if not _viasocket_owner_authorized():
        return jsonify({"error": "unauthorized"}), 401
    from viasocket_automations import run_action_flow
    from viasocket_http import is_configured
    if not is_configured():
        return jsonify({"error": "viasocket_not_configured"}), 503
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not chat:
        return jsonify({"error": "telegram_chat_id_not_configured"}), 409
    try:
        run_action_flow(
            _viasocket_owner_id(), "telegram", "Send_Message",
            {"chat": chat, "message_type": "text",
             "text_message": {"text": "Job Auto Apply: тестовое подключение viaSocket Telegram успешно."}},
        )
        return jsonify({"status": "sent"}), 200
    except Exception as exc:
        app.logger.warning("viaSocket Telegram test failed: %s", type(exc).__name__)
        return jsonify({"error": "telegram_test_failed"}), 502
