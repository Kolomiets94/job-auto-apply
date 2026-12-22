# Cloud browser and scheduled worker

This repository supports two browser runtimes through the existing Playwright
adapter:

- **Local Chromium** (default): bundled in the Playwright Docker image.
- **Browser Use Cloud**: an already-created Browser Use browser session exposed
  through a Chromium DevTools Protocol (CDP) WebSocket endpoint.

The adapter does not create Browser Use sessions or manage Browser Use billing.
Create a session using Browser Use's supported dashboard/API workflow, then
store its CDP endpoint as a secret in the deployment environment.

## Browser provider configuration

For the built-in browser:

```env
BROWSER_PROVIDER=local
```

For Browser Use Cloud:

```env
BROWSER_PROVIDER=browser_use
BROWSER_USE_CDP_URL=wss://<your-browser-use-session-cdp-endpoint>
```

The existing `BROWSER_CDP_URL` remains supported as a generic remote CDP
endpoint and as a compatibility fallback for `BROWSER_PROVIDER=browser_use`.
Do not commit CDP URLs or expose them in logs; they may contain session
credentials. Use Render's secret environment-variable UI.

The adapter fails closed if a selected remote provider has no endpoint or
cannot connect. It never silently falls back from a remote session to local
Chromium. Set `BROWSER_CDP_TIMEOUT_MS` to tune connection timeout
(1,000–120,000 ms; default 30,000 ms).

Browser Use is a browser transport, not a CAPTCHA bypass. If a site presents a
CAPTCHA, MFA prompt, identity check, or security challenge, the application
flow must stop and request human assistance.

## Dedicated Render Background Worker

A separate polling worker can be deployed from the same repository and branch:

1. In Render, create a **Background Worker** service for this repository.
2. Select the same branch as the web service.
3. Set the runtime to **Docker** and Dockerfile path to `Dockerfile.worker`.
4. Set the start command to `python scheduled_worker.py` only if Render asks
   for an override; the Dockerfile already supplies it.
5. Configure the same persistent `DATABASE_URL` used by the web service.
6. Set `DRY_RUN=1` and `HUNTER_SCHEDULED_QUEUE_ENABLED=1`.
7. Set `HUNTER_WORKER_ID` to a unique descriptive value (optional; a host-based
   identifier is generated when omitted).
8. Keep live-application and outbound-message approvals disabled until they
   have been separately reviewed.

The worker refuses to start unless all three safety prerequisites are present:
`DRY_RUN=1`, `HUNTER_SCHEDULED_QUEUE_ENABLED=1`, and `DATABASE_URL`.
It polls the durable queue, renews task leases while work is running, and
retries failed tasks according to the queue policy.

The web service can continue to enqueue tasks and wake one task in-process on
the existing free-tier path. A dedicated worker can independently poll the
same durable queue; leases prevent two workers from owning the same task.

## Rollout checklist

- Deploy the code to a staging service first.
- Configure the worker with the exact same database as the staging web service.
- Enable the queue flag on both staging services.
- Confirm the worker stays running without startup errors and does not claim a task while the queue is empty.
- Enqueue a harmless draft-only test task and verify one completion.
- Do not enable live application, email, or freelance submission flags as part
  of this rollout.
- Do not reuse browser cookies pasted into chat. Rotate any session credentials
  that may have been exposed and provide fresh state only through a secure
  secret-management interface.
