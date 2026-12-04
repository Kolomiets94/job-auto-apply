# BrowserAct integration

The project now includes an optional BrowserAct Workflow API client in
`browseract_client.py`. It is deliberately separate from the existing
Playwright application adapter: BrowserAct can be used for additional
published workflows without changing the existing vacancy collection or
application dispatch logic.

## Configure

Add these values to the deployment environment (Render or GitHub Actions
Secrets), never to source files:

- `BROWSERACT_API_KEY` — BrowserAct API key.
- `BROWSERACT_WORKFLOW_ID` — ID of a **published and tested** BrowserAct workflow.
- `BROWSERACT_PROFILE_ID` — optional saved browser profile for session reuse.

The API key is sent only as an HTTPS Bearer token. Do not paste it into issues,
logs, Telegram messages, or commits.

## Python usage

```python
from browseract_client import BrowserActClient

client = BrowserActClient()
task = client.run_task(
    input_parameters=[
        {"name": "job_url", "value": "https://example.com/jobs/123"}
    ],
    save_browser_data=False,
)
result = client.wait_for_task(task["id"], timeout=300)
print(result.get("status"))
```

The parameter names must match the published workflow's input schema. Use
`client.list_workflows()` and `client.get_workflow(workflow_id)` to inspect
available workflows and required inputs.

## Safety and rollout

- The client only starts and observes BrowserAct tasks. It does not itself
  submit applications or alter the existing dispatcher.
- Keep the existing draft-only default and explicit live-application approval.
- Do not configure a workflow to submit applications automatically until its
  behavior, candidate data, and platform rules have been reviewed.
- CAPTCHA, MFA, identity checks, and unknown employer questions must remain
  human-review steps; do not automate bypasses.
- BrowserAct has its own account-level usage/credit limits. This integration
  does not remove provider limits or guarantee unlimited execution.
- BrowserAct task IDs and output may contain personal/job data; avoid logging
  full payloads or credentials.

Official API reference: https://www.browseract.com/docs-api

## Worker integration

The optional review stage is wired into `worker.py` immediately after the normal
job-page enrichment stage. It is disabled by default and does not change vacancy
eligibility, ranking, application dispatch, or the draft-only/live-approval rules.

To enable it, configure the following deployment variables:

- `BROWSERACT_ENABLED=1` — explicitly enables the optional stage.
- `BROWSERACT_API_KEY` — secret BrowserAct API key.
- `BROWSERACT_WORKFLOW_ID` — ID of a published workflow that accepts `job_url`.
- `BROWSERACT_MAX_JOBS=5` — maximum jobs reviewed per worker run (hard-capped at 10).
- `BROWSERACT_TASK_TIMEOUT=180` — per-task wait timeout in seconds (hard-capped at 600).

The stage passes each job's public URL as the `job_url` input, waits for the
workflow to finish, and attaches task status/output to the lead record. A failed
BrowserAct request does not discard the lead or stop the normal pipeline.
Start with a published workflow that only reads job pages and returns structured
review data; do not configure it to submit applications. CAPTCHA, MFA and
unknown employer questions remain human-review steps.

Before enabling in production, verify the workflow's exact input parameter name
and output format in BrowserAct. The integration cannot be live-tested without
a valid API key and a published workflow ID.


## Current scope and next rollout phase

The current worker hook is a **read-only review stage**, not a general job
discovery crawler. It receives URLs already collected by the existing sources.
It does not yet search arbitrary job boards, normalize new listings, or fill and
submit application forms.

The workflow result is read from BrowserAct's `output.string` field; attached
files are retained separately as `output_files`. A task that enters a paused
state is returned to the worker as a human-interaction state rather than being
polled until timeout.

Recommended rollout:
1. Validate the read-only workflow on a small set of public vacancy URLs.
2. Add source-specific discovery workflows only for sites whose terms and
   technical access permit it; normalize their results into the existing lead
   schema and run the existing deduplication/ranking pipeline.
3. Treat application-form filling as a separate feature, initially draft-only.
   Require explicit human confirmation for MFA, CAPTCHA, identity checks, and
   employer-specific questions.
4. Only after duplicate protection, rate limits, audit logging, and end-to-end
   tests pass should any live submission path be enabled.


## Server-side job discovery

An additional optional discovery stage calls a separate published, read-only BrowserAct workflow without attaching to a user's local browser. Configure:

- BROWSERACT_DISCOVERY_ENABLED=1
- BROWSERACT_DISCOVERY_WORKFLOW_ID — published workflow accepting an input named search_query.
- BROWSERACT_DISCOVERY_MAX_QUERIES=5 — queries per worker run (hard-capped at 5).
- Reuse BROWSERACT_API_KEY and BROWSERACT_TASK_TIMEOUT from the review stage.

The workflow should search public vacancy pages and return JSON in output.string, either as an array or as an object containing a jobs, vacancies, or results array. Each job must contain title (or name) and an absolute HTTP(S) url; optional fields include description, company, location, work_mode, salary, experience, and published_at. The adapter normalizes results into the existing lead format, then normal deduplication, freshness checks, resume matching, eligibility, and ranking run unchanged. Missing or invalid output is ignored safely.

This is server-to-server API execution; no Opera, Safari, Chrome, or local browser connection is required. The documented Workflow API runs published workflows but does not author them, so a discovery workflow must first be created and published in BrowserAct. Keep discovery read-only. Application submission remains outside this stage; CAPTCHA, MFA, identity checks, and employer-specific questions remain human-review steps.
