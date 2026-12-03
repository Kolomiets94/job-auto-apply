# viaSocket integration plan — job-auto-apply

Status: approved by the project owner. Implementation target: `render-playwright-migration`.
Backend: Python/Flask. Use viaSocket's documented HTTP API port; do not add the Node SDK.

## Scope and guardrails

- Keep the existing vacancy search, ranking, HH Playwright application, approval gate, queue/history, direct outreach, SMTP fallback, and Telegram inbound webhook.
- Add a protected integrations page so the owner can connect Gmail and Telegram to viaSocket.
- Use one viaSocket webhook-triggered flow per fixed action, because the action is known before each run. Keep each flow's `script_id` and webhook URL server-side, scoped to the stable internal owner id.
- Do not add a Telegram trigger/subscription: the current Telegram webhook remains the sole inbound webhook.
- Do not migrate the scheduler. Keep the existing GitHub Actions hourly schedule; do not create a second cron or disable the existing schedule.
- Never commit secrets, connection ids, flow ids, webhook URLs, or user data. Keep credentials in Render environment / server-side storage.
- Do not send test email to an employer. Test sending only to the owner's own test mailbox and Telegram test target.
- Keep existing profile and filters unchanged. viaSocket does not restore HH authentication.

## Actions and input ownership

### Gmail — `gmail`

| Action | Key / version | inputData key | Source | When |
|---|---|---|---|---|
| Search email messages | `Search_Email_Messages` / `v23` | `search_mode` | Code constant: `ai` | Every run |
| Search email messages | `Search_Email_Messages` / `v23` | `ai_query` | Product AI: query for replies to recent applications, using known employer/company/role context | Every run |
| Search email messages | `Search_Email_Messages` / `v23` | `includeReplies` | Code constant: `true` | Every run |
| Search email messages | `Search_Email_Messages` / `v23` | `pagination.maxResults` | Code constant with a conservative cap | Every run |
| Search email messages | `Search_Email_Messages` / `v23` | `pagination.pageToken` | Product code from previous page, only when paging | Every run, conditional |
| Send email | `Send_Email` / `v57` | `to` | Product code from a verified employer contact on the selected vacancy | Every run |
| Send email | `Send_Email` / `v57` | `subject` | Product AI from vacancy/company context | Every run |
| Send email | `Send_Email` / `v57` | `messageBody` | Product AI drafts a tailored message from the approved outreach context | Every run |
| Send email | `Send_Email` / `v57` | `from` | Owner chooses once from Gmail `listOptions` after Connect; saved with the connection | Once after Connect |

Intentionally omitted for Gmail: `cc`, `bcc`, `fromName`, `replyTo`, `attachments`, `labelIds`, manual-search fields, and response-field selection unless a later tested requirement needs them. Never invent a sender address or a Gmail option id.

Execution: one webhook-triggered viaSocket flow for search and one for send. The product posts per-run input to the flow's viaSocket run URL. The send flow is called only from the existing approved outreach path; test it against the owner's own mailbox first. Keep SMTP as fallback until the Gmail flow has passed a real test.

### Telegram — `telegram`

| Action | Key / version | inputData key | Source | When |
|---|---|---|---|---|
| Send message | `Send_Message` / `v33` | `chat` | Existing configured `TELEGRAM_CHAT_ID`; no user-entered raw id | Every run |
| Send message | `Send_Message` / `v33` | `message_type` | Code constant: `text` | Every run |
| Send message | `Send_Message` / `v33` | `text_message.text` | Product code formats run summaries and alerts | Every run |

Intentionally omitted for Telegram: media, location, contact, poll, and buttons. Keep the existing direct Telegram inbound webhook unchanged. The viaSocket action is only an outbound delivery path, with the current direct Bot API sender retained as fallback until a real test succeeds.

Execution: one webhook-triggered viaSocket flow for outbound messages.

## Authentication and ownership

- Stable viaSocket user id: a fixed internal owner id for this single-owner product, never an email address.
- Browser receives only a short-lived (1 hour) embed token from a server endpoint protected by the existing owner/admin access mechanism.
- `VIASOCKET_ORG_ID`, `VIASOCKET_PROJECT_ID`, and `VIASOCKET_EMBED_SECRET` live only in Render environment settings.
- The owner connects Gmail and Telegram in the product's integrations page. The server verifies each returned `auth_id` against `listConnections(userId)` before saving it.
- Store auth ids, flow script ids, and run URLs server-side only. Validate ownership on every use. Do not expose them in HTML, API responses, logs, or Telegram messages.
- The Gmail sender address is selected from a live options list after connection and can be changed from the integrations page.

## Build and test order

1. Save this pointer and plan; add no secrets to Git.
2. Add the Python HTTP module and protected integrations page/endpoints.
3. Owner supplies viaSocket product keys through the official Copy page and configures them in Render; never paste keys into chat or commit them.
4. Owner connects Gmail and Telegram test accounts through the product page.
5. Read real action listings/options; test Gmail search against a test mailbox, Gmail send to the owner's own mailbox, and Telegram send to a test chat.
6. Only after each action passes, wire it into the existing worker/report paths. Keep each untested action disabled and preserve existing fallback.
7. Run the viaSocket check tool if Node.js is available; otherwise report that check as skipped, not passed.
8. Verify the existing GitHub Actions schedule remains the only scheduler. Do not alter it as part of this integration.

## Explicit non-goals

- No changes to HH login/session state.
- No changes to job targeting, ranking, or filters.
- No new Telegram trigger/webhook.
- No viaSocket cron migration or duplicate scheduler.
- No production employer email test.
