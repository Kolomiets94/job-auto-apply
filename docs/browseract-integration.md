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
    save_browser_data=True,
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
