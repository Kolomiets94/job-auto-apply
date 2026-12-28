# Application channel coverage

This document separates vacancy discovery from application delivery. A source appearing in search results does **not** mean the worker can submit an application to that source.

## Employment vacancy discovery

| Source | Discovery method | Availability / limitation |
|---|---|---|
| HeadHunter | Existing HH search adapter, including Yekaterinburg hybrid searches | Requires a valid HH session for browser submission. |
| Remote-job.ru | Public vacancy search pages | Browser submission adapter exists for supported forms. |
| Remote OK | Public remote-jobs feed/API | Discovery only unless an explicit supported application destination is extracted. |
| Habr Career | Public RSS | Discovery only; remote filter is applied to feed descriptions. |
| Trudvsem | Public open-data API | Discovery only; currently filters for explicit remote wording. |
| Jobicy | Public API keyword searches | Discovery only; international eligibility is checked separately. |
| Remotive | Public API keyword searches | Discovery only; international eligibility is checked separately. |
| We Work Remotely | Public RSS | Discovery only; frontend-title filter is applied. |
| Arbeitnow | Public job-board API | Discovery only; remote and frontend-title filters are applied. |
| Geekjob | Public vacancy listing | Discovery only. |
| Getmatch | Public junior remote frontend listing | Discovery only. |
| Zarplata.ru | Public junior remote developer listing | Discovery only. |
| SuperJob | Official API | Disabled until `SUPERJOB_API_KEY` is configured; discovery only. |
| Jooble | Official API | Disabled until `JOOBLE_API_KEY` is configured; discovery only. |

## Application delivery

| Delivery path | What the worker can do | Required conditions |
|---|---|---|
| HeadHunter | Fill and submit supported HH applications; count success only after confirmation | Valid session, configured resume/profile answers, `AUTO_BROWSER_APPLY=1`, `AUTO_APPLY_APPROVED=1`. |
| Remote-job.ru | Fill supported application forms; unconfirmed submission remains pending review | Required identity fields, browser configuration, both live-application approval gates. |
| Explicit application email | Send to an address explicitly labelled for applications in the vacancy text | SMTP credentials, `AUTO_SEND_EMAIL=1`, both live-application approval gates, permitted application time. A generic company contact is not treated as an application address. |
| External ATS forms | Conservative form handling on the exact HTTPS allowlist: Lever, Greenhouse, Workable, Ashby and SmartRecruiters hosts | A distinct application URL, identity fields, supported form structure, browser configuration and both live-application approval gates. CAPTCHA, MFA, unknown required fields, ambiguous forms and unconfirmed submissions stop or pause the flow. |
| Freelancehunt | API bid path exists | Token and explicit freelance enablement. Paid bids are blocked by default policy; this is a separate fallback from employment applications. |
| Other platforms | No direct submission is claimed | The vacancy is kept for review or marked as needing confirmation; no unsupported platform is treated as submitted. |

## Status semantics

- `SUBMITTED`: the adapter received the success evidence it requires.
- `SHORTLISTED`: potentially relevant, but sending is disabled or not configured.
- `NEEDS_CONFIRMATION` / `NEEDS_HUMAN`: the form, destination, required field, identity, or submission result needs review.
- `SKIPPED`: a policy gate, schedule, or unsupported paid action prevented sending.
- `FAILED`: the delivery attempt failed; this is not a successful application.

## Safety and scope

- Discovery and delivery are independent capabilities. A source may be listed above for discovery only.
- The worker must not bypass CAPTCHA, MFA, anti-bot controls, rate limits, access restrictions, or a site's terms.
- Do not use employer-only APIs as candidate application APIs.
- Keep live sending disabled until the account owner has configured their own identity, resume, session and explicit approval flags.
- A green CI run validates code tests, not the live behavior or terms compliance of every third-party platform.
- GitHub Actions scheduling is best-effort within the free-tier quotas; it is not a guaranteed 24/7 service.
