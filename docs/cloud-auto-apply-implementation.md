# Cloud auto-apply implementation plan

## Current verified state

- `worker.py` is the existing orchestration pipeline. Keep it as the single source of truth for discovery, ranking, duplicate checks, application limits, resume validation, and result reporting.
- `application_approval.py` is the fail-closed global live-application gate (`AUTO_APPLY_APPROVED`).
- Browser submission is performed by site-specific Playwright adapters in `browser_apply.py` and `external_form_apply.py`. They use `browser_runtime.py`. The added `Dockerfile` uses the official Playwright Python image, which includes Chromium; on Render the default runtime is therefore a headless browser inside the cloud container. `BROWSER_CDP_URL` remains an optional override for a separately hosted CDP browser.
- `browseract_client.py` starts and observes configured BrowserAct workflows. It does not define a generic job-application form-filling contract.
- `cloud-browser-agent/` is a separate Flask prototype. Its current Playwright endpoints only inspect public pages. Its task list is process-local memory and is lost on restart. The UI explicitly says it does not log in or submit applications.
- The manual GitHub Actions workflow `.github/workflows/run-hunter.yml` queues a draft run and waits for Telegram confirmation. It is not the production hourly scheduler.

## Target architecture

1. Preserve `worker.py` as the sole orchestrator. Do not create a second job-discovery or application queue in the cloud UI.
2. Introduce a browser-executor interface with a stable contract: submit a lead plus a prepared proposal; return one of `SUBMITTED`, `NEEDS_HUMAN`, `NEEDS_CONFIRMATION`, `SKIPPED`, or `FAILED`, with a machine-readable reason.
3. Keep site-specific adapters. Prefer the existing Playwright adapters where supported; use a remote browser provider only where it provides a documented, testable capability the current adapter lacks.
4. Persist browser sessions and task state in a durable store. Never store passwords or one-time codes in job records or logs. Session state must be encrypted at rest and scoped per user/site.
5. Apply all existing gates before browser execution: explicit global approval, browser-channel enablement, verified resume, host allowlist, duplicate check, per-hour/day/week limits, and application time policy.
6. Treat CAPTCHA, MFA, unexpected required questions, ambiguous forms, and unverified submission as non-success outcomes. Never bypass challenges or report success based only on clicking Submit.
7. Emit structured, redacted audit events for each attempt. Do not log resume contents, cover letters, credentials, cookies, or session storage.

## Configuration contract (proposed; not enabled by this document)

- `AUTO_APPLY_APPROVED=1`: existing global live-send approval.
- `AUTO_BROWSER_APPLY=1`: existing browser-channel switch; must remain independently required.
- `BROWSER_CDP_URL`: optional secret WebSocket/HTTP CDP endpoint for a separately hosted Chromium session. It is not required when deploying the supplied Playwright Docker image; without it, the worker launches Chromium inside the cloud container. When set, the worker connects to that remote browser and does not fall back to container Chromium if the endpoint fails.
- `BROWSER_CDP_TIMEOUT_MS`: bounded connection timeout (1,000–120,000 ms; default 30,000).
- `HH_STORAGE_STATE_JSON`: optional bootstrap state for the first authenticated HH session. Treat it as a credential; never commit or log it.
- `BROWSER_SESSION_ENCRYPTION_KEY`: required to persist refreshed HH storage state. It must be URL-safe base64 encoding of exactly 32 random bytes (AES-256-GCM). Without it, database session persistence is disabled. Encrypted records expire after 30 days by default; `BROWSER_SESSION_TTL_DAYS` can set a bounded 1–365 day lifetime.
- `DATABASE_URL`: use the same durable PostgreSQL database already used by `queue_store.py`; do not rely on the local SQLite file on an ephemeral cloud filesystem.

The supplied Docker image provides the browser runtime in the cloud container; a separate remote-browser provider is optional, not a deployment prerequisite. If an external provider is used, the adapter relies on Playwright's CDP connection rather than a provider-specific SDK. The encrypted session store saves updated cookies/origins in the shared database after each HH browser run; the database stores ciphertext only. The existing scheduled task queue already persists tasks with leases and can reclaim abandoned work after a worker crash.

Infrastructure audit (2026-12-22): a Neon project named `job-auto-apply-history` is active and contains the expected `leads`, `hunter_run_tasks`, `hunter_scheduled_runs`, and `outreach` tables; the queue tables have existing rows and the `leads` schema matches the application's PostgreSQL adapter. A separate Neon project named `job-auto-apply-db` has its default branch archived. Render exposes only the presence of `DATABASE_URL`, not its value, so it is not yet verified that the deployed service points to the active `job-auto-apply-history` project. Do not change the connection until that mapping is confirmed.
- Provider credentials and profile/session identifiers belong only in the deployment secret store, never in source control.

No live-application environment variable should be enabled by a code change or deployment default. The default must remain draft-only.

## Implementation sequence

### Phase 1 — executor contract and safety tests
- Added a normalized, fail-closed browser result contract and dispatcher integration.
- Added a shared Playwright runtime that supports remote CDP and refuses local fallback when a configured remote endpoint fails.
- Added unit tests for the executor contract and remote/local browser selection. GitHub Actions passed on the prior PR head; the newest session-expiry commit still requires a fresh CI run.
- Broader gate, challenge, and ambiguous-form regression coverage remains part of validation.

### Phase 2 — durable state and remote sessions
- Added AES-256-GCM encrypted browser session storage backed by the existing PostgreSQL/SQLite database abstraction, with a default 30-day expiry and a configurable 1–365 day TTL. Expired ciphertext is deleted on read.
- HH adapter now loads the stored session when no bootstrap session environment variable is provided, and saves refreshed browser state after each run.
- Added tests for encrypted round-trip, wrong-key rejection, missing-key behavior, deletion, expiry, TTL bounds, and adapter integration.
- The existing scheduled-task queue already persists work and reclaims expired worker leases; no duplicate queue was introduced.
- Still required operationally: confirm that `DATABASE_URL` points to durable PostgreSQL and generate/store `BROWSER_SESSION_ENCRYPTION_KEY`. A separate browser provider is not required when using the supplied Playwright Docker image.

### Phase 3 — worker integration
- Route eligible leads from the existing dispatcher to the selected executor.
- Keep existing adapters as fallbacks only where explicitly configured.
- Verify submission using provider/browser evidence and persist the outcome before reporting it.

### Phase 4 — staged rollout
- Run in inspect/draft mode first.
- Run a small allowlisted test cohort with live submission disabled.
- Enable live submission only after the owner configures secrets, verifies the account sessions and resumes, and explicitly turns on both approval gates.

## Acceptance criteria

- The scheduled worker runs without a desktop browser or manual local process when deployed from the supplied Playwright Docker image; no external CDP provider is required.
- Restarting the cloud service does not lose queued tasks or encrypted browser session state when `DATABASE_URL` points to durable PostgreSQL and the encryption key is retained.
- A disabled approval gate results in zero submit actions.
- A missing/invalid resume, duplicate, over-limit lead, non-allowlisted host, CAPTCHA, MFA, or unknown required question never produces a `SUBMITTED` result.
- Every `SUBMITTED` result has verifiable post-submit evidence and a durable audit record.
- Tests cover success, timeout, provider outage, challenge, duplicate, and restart/recovery paths.

## Important boundary

This branch now contains a Playwright Docker image with Chromium, an optional remote-CDP connection adapter, encrypted HH browser-session persistence, and routes the existing site-specific Playwright application handlers through it. It is not yet a complete unattended cloud deployment: the Render service still deploys another branch, the durable target of `DATABASE_URL` has not been confirmed, and no `BROWSER_SESSION_ENCRYPTION_KEY` has been added to Render. A separate remote browser provider is optional. The main scheduled-task queue already persists work and recovers expired leases, but the cloud-browser-agent demo still has an in-memory task list. Live applications remain disabled unless the owner independently configures the existing approval gates. Do not claim autonomous operation until provider sessions, durable database configuration, worker scheduling, and end-to-end verification are configured and tested.
