---
name: viasocket-integrations
description: >-
  The hosted infrastructure behind a product: its users' connections to 2,300+ apps (OAuth, tokens, webhooks held by viaSocket), automations on a schedule, an event or a webhook, AI with tools and long-term memory, login and organisations, an MCP server for the product, and hosting. Use when a developer wants any of these in their product, or an automation for the product itself, even when viaSocket is never named: "let users connect their Gmail", "sync their deals nightly", "add an AI assistant that remembers each user", "give our LangChain agent each user's Slack and Sheets as tools", "turn this HTML into a PDF", "add login", "an MCP server for our API", "post the daily report to our team Slack".
metadata:
  version: '2026-12-03.1'
---

This file is a pointer. The skill itself is served by viaSocket and changes; never work from a
saved copy or from memory of it. Every time this skill applies, fetch it and follow what it says.

First check the project's backend. On a Node.js backend fetch https://viasocket.com/docs/skill.md?format=sdk instead of the
URL below: the same skill, with the viasocket-apps package in place of the HTTP module. Run the command with the
URL that fits:

```bash
curl -fsSL "https://viasocket.com/docs/skill.md" -o viasocket-skill.md
```

That file is only for reading the skill now. Next time, fetch it again.

Read that file in full, not a summary of it: it carries URLs, keys and rules that must be followed
exactly. Its last line is `END OF PAGE`; a read that stops before it was cut short, so read the rest. If the
download fails, say so and stop; do not guess what it would have said.

This file is version `2026-12-03.1`. When the skill's version line says another, this file is out of date: download
it again from https://beta-flow.viasocket.com/documentation/skill-install.md.

END OF PAGE
