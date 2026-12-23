from flask import Flask, jsonify, request
import hmac
import os
import re
import threading
from datetime import datetime, timezone
from main import collect
from profit_ranker import rank_leads, FREELANCE_SOURCES
from queue_store import enqueue, list_queue, list_outreach, update_outreach_status, build_outcome_feedback_report
from proposal_writer import make_proposal
from worker import run as run_worker

app=Flask(__name__)


_telegram_setup_lock = threading.Lock()
_telegram_setup_done = False


@app.before_request
def _complete_one_time_telegram_setup():
    """Register the fixed Telegram webhook once when Render checks the service health."""
    global _telegram_setup_done
    if request.path != "/" or request.method != "GET" or _telegram_setup_done:
        return None
    with _telegram_setup_lock:
        if _telegram_setup_done:
            return None
        print("Telegram one-time webhook setup: checking server-side configuration", flush=True)
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or os.getenv("BOT_TOKEN", "").strip()
        secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
        if not token or len(secret) < 32:
            print(
                "Telegram one-time setup skipped: bot_token_present=%s webhook_secret_valid=%s"
                % (bool(token), len(secret) >= 32),
                flush=True,
            )
            # Missing optional credentials are terminal for this process.
            # Render health checks repeatedly hit "/", so avoid log spam.
            _telegram_setup_done = True
            return None
        try:
            import requests
            response = requests.post(
                f"https://api.telegram.org/bot{token}/setWebhook",
                json={
                    "url": "https://job-freelance-hunter.onrender.com/telegram/webhook",
                    "secret_token": secret,
                    "allowed_updates": ["message"],
                },
                timeout=15,
            )
            response.raise_for_status()
            if response.json().get("ok"):
                _telegram_setup_done = True
                print("Telegram webhook registered by one-time setup", flush=True)
            else:
                print("Telegram one-time webhook setup was rejected", flush=True)
        except Exception:
            app.logger.exception("Telegram one-time webhook setup request failed")
    return None


def _authorized():
    expected = os.getenv("HUNTER_RUN_TOKEN", "").strip()
    provided = request.headers.get("Authorization", "")
    return bool(expected) and hmac.compare_digest(provided, "Bearer " + expected)


def _scheduler_workflow_allowed(claims):
    """Allow only the protected scheduled and manual draft-run workflows."""
    allowed_workflows = {
        "Kolomiets94/job-auto-apply/.github/workflows/hourly-job-hunter.yml@refs/heads/main",
        "Kolomiets94/job-auto-apply/.github/workflows/run-hunter.yml@refs/heads/main",
        "Kolomiets94/job-auto-apply/.github/workflows/staging-draft-hunter.yml@refs/heads/main",
    }
    return (
        claims.get("repository") == "Kolomiets94/job-auto-apply"
        and claims.get("ref") == "refs/heads/main"
        and claims.get("workflow_ref") in allowed_workflows
        and claims.get("event_name") in ("schedule", "workflow_dispatch")
    )


def _scheduler_claims(audience=None):
    """Return verified GitHub Actions OIDC claims for this repository/workflow."""
    if audience is None:
        base = os.getenv(
            "HUNTER_SCHEDULER_AUDIENCE_BASE",
            "https://job-freelance-hunter.onrender.com",
        ).strip().rstrip("/")
        audience = base + "/run/scheduled"
    provided = request.headers.get("Authorization", "")
    if not provided.startswith("Bearer "):
        return None
    token = provided[7:].strip()
    if not token:
        return None
    try:
        import jwt
        from jwt import PyJWKClient
        jwks = PyJWKClient("https://token.actions.githubusercontent.com/.well-known/jwks")
        signing_key = jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=audience,
            issuer="https://token.actions.githubusercontent.com",
        )
        return claims if _scheduler_workflow_allowed(claims) else None
    except Exception:
        app.logger.warning("Scheduled request rejected: invalid GitHub OIDC token")
        return None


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


@app.get("/health/scheduled-queue")
def scheduled_queue_health():
    """Authenticated, read-only scheduler diagnostics; never expose task payloads or worker IDs."""
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    enabled = os.getenv("HUNTER_SCHEDULED_QUEUE_ENABLED", "").strip().lower() in ("1", "true", "yes")
    if not enabled:
        return jsonify({
            "queue_enabled": False,
            "mode": "legacy",
            "message": "Durable scheduled queue is disabled; no queue tasks are expected.",
        })
    try:
        from scheduled_tasks import scheduled_task_summary
        summary = scheduled_task_summary(limit=10)
        for task in summary["recent_tasks"]:
            error = str(task.pop("last_error", "") or "")
            if error:
                error = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [redacted]", error)
                error = re.sub(
                    r"(?i)\b(password|secret|token|api[_-]?key|authorization)\b\s*[:=]\s*([^\s,;]+)",
                    r"\1=[redacted]", error,
                )
                error = re.sub(r"https?://\S+", "[url]", error)
            task["last_error"] = error[:160] if error else None
        return jsonify({"queue_enabled": True, **summary})
    except Exception:
        app.logger.warning("Scheduled queue diagnostics unavailable", exc_info=True)
        return jsonify({"queue_enabled": True, "status": "unavailable"}), 503

@app.get("/outreach")
def outreach():
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    try:
        limit = max(1, min(int(request.args.get("limit", "100")), 500))
    except ValueError:
        return jsonify({"error": "invalid_limit"}), 400
    return jsonify({
        "items": list_outreach(limit=limit),
        "feedback_report": build_outcome_feedback_report(),
    })


@app.post("/outreach/<outreach_id>/status")
def update_outreach(outreach_id):
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "json_object_required"}), 400
    status = payload.get("status")
    reason = payload.get("feedback_reason")
    try:
        updated = update_outreach_status(
            outreach_id,
            status,
            feedback_reason=reason,
        )
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    if not updated:
        return jsonify({"error": "outreach_not_found"}), 404
    return jsonify({"status": "updated", "outreach_id": outreach_id})


@app.post("/telegram/register-webhook")
def register_telegram_webhook():
    """Register this service's fixed Telegram webhook without exposing bot credentials."""
    setup_key = os.getenv("TELEGRAM_WEBHOOK_SETUP_KEY", "").strip()
    setup_provided = request.headers.get("X-Telegram-Setup-Key", "")
    setup_authorized = bool(setup_key) and hmac.compare_digest(setup_provided, setup_key)
    if not (_authorized() or setup_authorized):
        return jsonify({"error": "unauthorized"}), 401
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or os.getenv("BOT_TOKEN", "").strip()
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not token or not secret:
        return jsonify({"error": "telegram_configuration_missing"}), 503
    if len(secret) < 32:
        return jsonify({"error": "webhook_secret_too_short"}), 503
    try:
        import requests
        response = requests.post(
            f"https://api.telegram.org/bot{token}/setWebhook",
            json={
                "url": "https://job-freelance-hunter.onrender.com/telegram/webhook",
                "secret_token": secret,
                "allowed_updates": ["message"],
            },
            timeout=15,
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or not result.get("ok"):
            app.logger.warning("Telegram webhook registration was rejected by Telegram")
            return jsonify({"error": "telegram_registration_failed"}), 502
    except Exception:
        app.logger.exception("Telegram webhook registration request failed")
        return jsonify({"error": "telegram_registration_failed"}), 502
    return jsonify({"status": "registered", "webhook": "/telegram/webhook"})


@app.post("/telegram/webhook")
def telegram_webhook():
    """Receive authenticated Telegram bot commands; never sends employer messages."""
    expected = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not expected or not hmac.compare_digest(supplied, expected):
        return jsonify({"error": "unauthorized"}), 401
    update = request.get_json(silent=True)
    if not isinstance(update, dict):
        return jsonify({"error": "invalid_update"}), 400
    try:
        from telegram_control import handle_update
        outcome = handle_update(update)
        # If chat routing is not configured, expose only the private-chat ID
        # needed to finish setup; never log message text or bot credentials.
        message = update.get("message") if isinstance(update, dict) else None
        chat = message.get("chat") if isinstance(message, dict) else None
        chat_id = chat.get("id") if isinstance(chat, dict) and chat.get("type") == "private" else ""
        print(
            "Telegram update processed: status=%s reason=%s command=%s private_chat_id=%s"
            % (
                outcome.get("status") if isinstance(outcome, dict) else "unknown",
                outcome.get("reason", "") if isinstance(outcome, dict) else "",
                outcome.get("command", "") if isinstance(outcome, dict) else "",
                chat_id if isinstance(outcome, dict) and outcome.get("reason") in ("chat_not_configured", "chat_mismatch") else "",
            ),
            flush=True,
        )
    except Exception:
        app.logger.exception("Telegram control update failed")
        return jsonify({"error": "update_failed"}), 500
    return jsonify({"ok": True})


@app.post("/run")
def run_hunter():
    # Never allow anonymous internet requests to submit real job applications.
    if not _authorized():
        return jsonify({"error": "unauthorized"}), 401
    if request.headers.get("X-Hunter-Live-Approval", "") != "APPLY":
        return jsonify({"error": "explicit_live_approval_required"}), 403
    return jsonify(run_worker())


@app.get("/run/scheduled/external/health")
def external_scheduler_health():
    """Monitor the most recent expected run without exposing queue internals."""
    expected = os.getenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "").strip()
    provided = request.headers.get("X-Hunter-Scheduler-Key", "").strip()
    if not expected or len(expected) < 32 or not hmac.compare_digest(provided, expected):
        return jsonify({"error": "unauthorized"}), 401
    try:
        from datetime import timedelta
        from scheduled_tasks import scheduled_task_status
        now = datetime.now(timezone.utc)
        candidates = []
        for days_back in (0, 1):
            day = now.date() - timedelta(days=days_back)
            for hour in (3, 5, 7, 9, 11):
                scheduled = datetime(day.year, day.month, day.day, hour, 25, tzinfo=timezone.utc)
                if scheduled <= now:
                    candidates.append(scheduled)
        if not candidates:
            return jsonify({"status": "waiting_for_first_daily_run"}), 200
        expected_at = max(candidates)
        task_id = expected_at.strftime("%Y-%m-%dT%H")
        age_seconds = int((now - expected_at).total_seconds())
        task = scheduled_task_status(task_id)
        if not task:
            state = "missing"
            status_code = 200 if age_seconds <= 45 * 60 else 503
        else:
            state = task["status"]
            status_code = 200
            if state == "failed" or (state in ("pending", "running") and age_seconds > 45 * 60):
                status_code = 503
        return jsonify({
            "status": state,
            "task_id": task_id,
            "age_seconds": age_seconds,
            "telegram_confirmed": bool(task and state == "completed"),
        }), status_code
    except Exception:
        app.logger.warning("External scheduler health check unavailable", exc_info=True)
        return jsonify({"error": "scheduler_health_unavailable"}), 503


@app.post("/run/scheduled/external")
def run_scheduled_external():
    """Idempotent draft-only trigger for a separately configured free cron provider."""
    expected = os.getenv("HUNTER_EXTERNAL_SCHEDULER_TOKEN", "").strip()
    provided = request.headers.get("X-Hunter-Scheduler-Key", "").strip()
    if not expected or len(expected) < 32 or not hmac.compare_digest(provided, expected):
        return jsonify({"error": "unauthorized"}), 401
    if os.getenv("DRY_RUN", "").strip().lower() not in ("1", "true", "yes"):
        return jsonify({"error": "draft_mode_required"}), 409
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"error": "persistent_database_required"}), 503
    if os.getenv("HUNTER_SCHEDULED_QUEUE_ENABLED", "").strip().lower() not in ("1", "true", "yes"):
        return jsonify({"error": "scheduled_queue_required"}), 503

    slot = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
    try:
        from scheduled_tasks import enqueue_scheduled_task
        from scheduled_worker import start_one_task
        inserted = enqueue_scheduled_task(
            slot, {"event_name": "external-cron", "source": "independent-trigger"}
        )
        # Even an idempotent duplicate request wakes a pending/expired task.
        start_one_task(run_worker)
    except Exception:
        app.logger.exception("External scheduled trigger could not enqueue or wake worker")
        return jsonify({"error": "schedule_queue_unavailable"}), 503
    status = "queued" if inserted else "already_queued"
    print("[scheduled-external] persisted task", slot, status, flush=True)
    return jsonify({"status": status, "task_id": slot}), 202 if inserted else 200


@app.post("/run/scheduled")
def run_scheduled():
    """A fast, idempotent trigger for a free external HTTP scheduler.

    The endpoint is intentionally draft-only until live sending, persistent
    storage, and the application channels have been reviewed together.
    """
    claims = _scheduler_claims()
    if not claims:
        return jsonify({"error": "unauthorized"}), 401
    if os.getenv("DRY_RUN", "").strip().lower() not in ("1", "true", "yes"):
        return jsonify({"error": "draft_mode_required"}), 409
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"error": "persistent_database_required"}), 503

    hour_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
    if claims.get("event_name") == "workflow_dispatch":
        run_id = str(claims.get("run_id") or "").strip()
        run_attempt = str(claims.get("run_attempt") or "").strip()
        if not run_id.isdigit() or not run_attempt.isdigit():
            return jsonify({"error": "manual_run_identity_missing"}), 401
        slot = f"manual:{run_id}:{run_attempt}"
    else:
        slot = hour_utc
        run_id = ""

    # Optional durable queue. On the free web-service plan, the web process
    # consumes one task in a daemon thread; a later scheduled trigger can reclaim
    # an expired lease if Render restarts or spins the service down.
    if os.getenv("HUNTER_SCHEDULED_QUEUE_ENABLED", "").strip().lower() in ("1", "true", "yes"):
        try:
            from scheduled_tasks import enqueue_scheduled_task
            from scheduled_worker import start_one_task
            inserted = enqueue_scheduled_task(
                slot, {"run_id": run_id, "event_name": claims.get("event_name", "schedule")}
            )
            start_one_task(run_worker)
        except Exception:
            app.logger.exception("Could not enqueue or start scheduled run")
            return jsonify({"error": "schedule_queue_unavailable"}), 503
        status = "queued" if inserted else "already_queued"
        print("[scheduled] persisted task", slot, status, flush=True)
        response = {"status": status, "task_id": slot, "hour_utc": hour_utc}
        if run_id:
            response["run_id"] = run_id
        return jsonify(response), 202 if inserted else 200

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
    response = {"status": "started", "hour_utc": hour_utc}
    if run_id:
        response["run_id"] = run_id
    return jsonify(response), 202

@app.get("/run/scheduled/status/<task_id>")
def scheduled_run_status(task_id):
    """Return one task's durable state to the same verified GitHub workflow."""
    base = os.getenv(
        "HUNTER_SCHEDULER_AUDIENCE_BASE",
        "https://job-freelance-hunter.onrender.com",
    ).strip().rstrip("/")
    claims = _scheduler_claims(audience=base + "/run/scheduled/status")
    if not claims:
        return jsonify({"error": "unauthorized"}), 401
    if not re.fullmatch(r"(?:\d{4}-\d{2}-\d{2}T\d{2}|manual:\d+:\d+)", task_id):
        return jsonify({"error": "invalid_task_id"}), 400
    try:
        from scheduled_tasks import scheduled_task_status
        task = scheduled_task_status(task_id)
        if not task:
            return jsonify({"task_id": task_id, "status": "not_found"}), 404
        error = str(task.get("last_error") or "")
        error = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [redacted]", error)
        error = re.sub(
            r"(?i)\b(password|secret|token|api[_-]?key|authorization)\b\s*[:=]\s*([^\s,;]+)",
            r"\\1=[redacted]", error,
        )
        error = re.sub(r"https?://\S+", "[url]", error)
        return jsonify({
            "task_id": task["id"],
            "status": task["status"],
            "attempts": task["attempts"],
            "updated_at": task["updated_at"],
            "last_error": error[:160] if error else None,
            "telegram_confirmed": task["status"] == "completed",
        })
    except Exception:
        app.logger.warning("Scheduled task status unavailable", exc_info=True)
        return jsonify({"error": "scheduled_status_unavailable"}), 503


@app.get("/health/resume/status")
def public_resume_status():
    """Read-only resume configuration probe; never expose resume content or identity."""
    try:
        from worker import load_resume_text
        configured = bool(load_resume_text().strip())
        if os.getenv("RESUME_TEXT", "").strip():
            source = "RESUME_TEXT"
        elif os.getenv("RESUME", "").strip():
            source = "RESUME"
        else:
            source = "RESUME_FILE"
        return jsonify({
            "resume_configured": configured,
            "source": source if configured else "none",
            "resume_alias_present": bool(os.getenv("RESUME", "").strip()),
            "resume_text_present": bool(os.getenv("RESUME_TEXT", "").strip()),
        })
    except Exception:
        app.logger.warning("Public resume configuration check failed")
        return jsonify({"resume_configured": False, "source": "unavailable"}), 503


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
            # Deploy-triggered diagnostics are always drafts, even if live
            # application approval is configured for a separate manual run.
            report = run_worker(force_dry_run=True)
            stats = report.get("stats", {})
            fields = ("found", "fresh_unique", "unique_checked", "ranked",
                      "job_ranked", "job_actionable", "drafted", "submitted",
                      "smtp_configured", "freelancehunt_token_configured",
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


_start_one_shot_from_deploy()


def _load_persisted_hh_session():
    """Load only encrypted persisted HH state; never probe bootstrap cookies."""
    try:
        from browser_session_store import load_browser_session
        state = load_browser_session("hh")
        return state if isinstance(state, dict) and state.get("cookies") else None
    except Exception as exc:
        error_code = exc.args[0] if isinstance(exc, Exception) and exc.args else ""
        if error_code not in {
            "invalid_session_encryption_key",
            "browser_session_decryption_failed",
            "browser_session_state_too_large",
        }:
            error_code = "session_store_error"
        print(
            "[hh-readonly-diagnostic] persisted session check failed",
            type(exc).__name__,
            error_code,
            flush=True,
        )
        return None


def _hh_session_state_available():
    # Match the exact resolver used by the collectors: encrypted DB state first,
    # then the Render HH_STORAGE_STATE_JSON bootstrap value.
    try:
        from browser_apply import _storage_state
        state = _storage_state()
        return isinstance(state, dict) and bool(state.get("cookies"))
    except Exception as exc:
        print("[hh-readonly-diagnostic] session resolver failed",
              type(exc).__name__, flush=True)
        return False


def _start_hh_readonly_diagnostic():
    """Check HH login from Render's own session state; never submits applications."""
    if not _hh_session_state_available():
        print("[hh-readonly-diagnostic] skipped: session state missing or unavailable", flush=True)
        return

    def run_diagnostic():
        try:
            from hh_diagnostics import diagnose
            from browser_apply import _storage_state
            session_state = _storage_state()
            if not isinstance(session_state, dict) or not session_state.get("cookies"):
                print("[hh-readonly-diagnostic] skipped: session state missing or invalid", flush=True)
                return
            result = diagnose(storage_state=session_state)
            safe_result = {
                key: result.get(key)
                for key in ("api", "api_http_status", "session", "web_search")
                if key in result
            }
            print("[hh-readonly-diagnostic] result", safe_result, flush=True)
        except Exception as exc:
            print(
                "[hh-readonly-diagnostic] failed",
                type(exc).__name__,
                flush=True,
            )

    threading.Thread(
        target=run_diagnostic,
        name="hh-readonly-diagnostic",
        daemon=True,
    ).start()


_start_hh_readonly_diagnostic()

@app.get("/health/application-readiness")
def application_readiness():
    """Expose configuration presence only; never return secrets, tokens or resume data."""
    from application_approval import live_applications_approved
    hh_session = _hh_session_state_available()
    smtp_configured = all(
        os.getenv(key, "").strip()
        for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
    )
    freelancehunt_configured = bool(
        os.getenv("FREELANCEHUNT_TOKEN", "").strip()
        and os.getenv("AUTO_FREELANCE_APPLY", "").strip() == "1"
    )
    remote_job_configured = all(
        os.getenv(key, "").strip()
        for key in ("REMOTE_JOB_NAME", "REMOTE_JOB_PHONE")
    ) and bool(os.getenv("REMOTE_JOB_EMAIL", "").strip() or os.getenv("SMTP_USER", "").strip())
    dry_run = os.getenv("DRY_RUN", "0").strip().lower() in ("1", "true", "yes")
    return jsonify({
        "dry_run": dry_run,
        "live_approval": live_applications_approved(),
        "resume_configured": bool(__import__("worker").load_resume_text().strip()),
        "hh_browser_enabled": os.getenv("AUTO_BROWSER_APPLY", "").strip() == "1",
        "hh_session_present": hh_session,
        "email_enabled": os.getenv("AUTO_SEND_EMAIL", "").strip() == "1",
        "smtp_configured": smtp_configured,
        "remote_job_browser_enabled": os.getenv("AUTO_BROWSER_APPLY", "").strip() == "1" and remote_job_configured,
        "freelancehunt_api_enabled": freelancehunt_configured,
        "database_configured": bool(os.getenv("DATABASE_URL", "").strip()),
    })


@app.get("/run/scheduled/result/<task_id>")
def scheduled_run_result(task_id):
    """Return the persisted report for one draft run to its verified GitHub workflow."""
    base = os.getenv(
        "HUNTER_SCHEDULER_AUDIENCE_BASE",
        "https://job-freelance-hunter.onrender.com",
    ).strip().rstrip("/")
    claims = _scheduler_claims(audience=base + "/run/scheduled/result")
    if not claims:
        return jsonify({"error": "unauthorized"}), 401
    if not re.fullmatch(r"(?:\d{4}-\d{2}-\d{2}T\d{2}|manual:\d+:\d+)", task_id):
        return jsonify({"error": "invalid_task_id"}), 400
    try:
        from queue_store import get_scheduled_run_result
        result = get_scheduled_run_result(task_id)
        if not result:
            return jsonify({"task_id": task_id, "error": "run_result_not_found"}), 404
        return jsonify(result)
    except Exception:
        app.logger.warning("Scheduled run result unavailable", exc_info=True)
        return jsonify({"error": "scheduled_result_unavailable"}), 503
