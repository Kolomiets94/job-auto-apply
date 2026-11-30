# Free independent scheduler and watchdog setup

This adds a second scheduling provider alongside GitHub Actions. It is an availability improvement, **not a hard uptime guarantee**: cron-job.org states that it has no service guarantee/SLA.

## 1. Configure one secret in Render

Do this manually in the Render dashboard for `job-freelance-hunter`:

1. Generate a random secret locally, for example: `openssl rand -hex 32`.
2. Add an environment variable named `HUNTER_EXTERNAL_SCHEDULER_TOKEN` with that value.
3. Do not paste the value into GitHub, Telegram, this repository, or a chat.
4. Keep `DRY_RUN=1`, `HUNTER_SCHEDULED_QUEUE_ENABLED=1`, and the existing database configuration unchanged.

The external trigger refuses requests unless the secret is at least 32 characters, the persistent database is configured, the durable queue is enabled, and draft-only mode is active.

## 2. Create the independent trigger at cron-job.org

The free cron-job.org service supports custom HTTP methods and headers. Create a job with:

- URL: `https://job-freelance-hunter.onrender.com/run/scheduled/external`
- Method: `POST`
- Schedule: `17 3-11 * * *` (UTC), which is every hour from 08:17 through 16:17 in Yekaterinburg (UTC+5), matching GitHub Actions
- Custom header: `X-Hunter-Scheduler-Key: <the Render secret>`
- Response saving: off, to avoid retaining unnecessary response data

A first enqueue returns HTTP 202. An idempotent repeat for the same UTC hour returns HTTP 200. Both are expected. The task ID is the UTC hour, so the GitHub and external triggers cannot create two independent runs for the same hour.

Enable cron-job.org failure/recovery notifications in its account settings.

## 3. Create a separate watchdog job

Create another cron-job.org job:

- URL: `https://job-freelance-hunter.onrender.com/run/scheduled/external/health`
- Method: `GET`
- Schedule: every 10 minutes
- Custom header: the same `X-Hunter-Scheduler-Key`
- Enable failure/recovery notifications

The watchdog checks the most recent expected scheduled slot. It returns HTTP 503 when the expected task is still missing after a 45-minute grace period, remains pending/running too long, or has exhausted retries. A completed task is healthy only when the durable worker marked it completed after Telegram returned `SENT`.

## 4. Verify without triggering a run

Do not use the cron-job.org “Test run” button: it would enqueue a real scheduled collection task. Instead, save the jobs and wait for the next planned execution. Inspect the cron-job.org execution history and the Telegram report. The GitHub workflow also waits for the task's durable completion and Telegram confirmation.

## References

- [cron-job.org free scheduling and custom HTTP requests](https://cron-job.org/en/)
- [cron-job.org FAQ: custom headers and POST requests](https://cron-job.org/en/faq/)
- [cron-job.org terms: no uptime or performance guarantee](https://cron-job.org/en/tos/)

No paid credits or paid monitoring products are required. The Render environment variable must be added by the account owner; this repository change cannot set production secrets.
