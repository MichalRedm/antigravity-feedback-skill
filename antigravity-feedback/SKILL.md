---
name: antigravity-feedback
description: Submit feedback (bug reports, feature requests, auth/billing issues, Remote Control issues, general feedback) to the Antigravity team autonomously, exactly as the in-app Settings > Give Feedback form does. Use when the user asks to send, file, report or submit feedback or a bug to Antigravity/Google, or when you notice a malfunction in the Antigravity harness itself (a tool, the UI rendering, the language server, auth/quota, remote control) that is not caused by the user's code. Don't use for bugs in the user's own project or third-party tools.
---

# Antigravity feedback

Sends feedback to the Antigravity team with a script that replicates the app's "Give Feedback" form (a direct POST to
Google's Listnr feedback backend, with an optional redacted-diagnostics attachment and screenshot). No UI interaction needed.
Full form spec and request format: [references/form-spec.md](references/form-spec.md).

## When to send

- **User asked** ("send feedback", "report this bug", "request this feature"): draft the text, send it, then report what was sent.
- **You notice an Antigravity harness defect on your own** (a built-in tool errors or misbehaves, the language server returns
  unexpected errors, UI/agent-step rendering is broken, quota/auth looks wrong, Remote Control flaky): you may file a
  **Bug Report** autonomously. Before doing so:
  1. Confirm it is the harness, not the user's code/config or a flaky third-party service. Retry once; try to find a minimal repro.
  2. Check you have not already reported the same issue in this conversation (keep a note; one report per distinct issue).
  3. Do not send autonomously for feature requests or general opinions unless the user asked. Propose them instead.
  4. Tell the user afterwards in one or two lines: type, one-line summary, whether logs/email were attached.
- If the user has said not to auto-report, only report on request.

## Never include
Secrets (tokens, API keys, passwords, cookies), contents of private files, other people's personal data, or the user's code
unless it is the minimal snippet needed to reproduce. Logs are redacted automatically, but the description is not, so write it carefully.

## Procedure

1. Pick the type (`bug-report`, `feature-request`, `auth-and-billing`, `remote-control-issue`, `general-feedback`).
   Compose the text following the per-type guidance in the spec (description >= 10 chars; bug reports also need steps to reproduce >= 5 chars).
2. Write the description (and steps) to files under the scratch dir, so quoting is never an issue.
3. Dry run first and read the summary: `python <skill>/scripts/submit_feedback.py --type ... --description-file d.md [--steps-file s.md] --dry-run`
4. Send (same command without `--dry-run`). Success prints `HTTP 200 - feedback submitted`.

```powershell
python "$env:USERPROFILE\.gemini\config\skills\antigravity-feedback\scripts\submit_feedback.py" `
  --type bug-report --description-file d.md --steps-file s.md [--screenshot shot.png]
```

Options: `--no-logs` (skip the server-log attachment; the form attaches it by default and it is recommended for bug,
auth/billing and Remote Control reports; skip it for feature requests and general feedback), `--anonymous` (omit account email; requires `--no-logs`),
`--screenshot PATH` (image <= 10 MB, add one for visual/UI bugs; capture it first), `--save-payload PATH`.

## Requirements and troubleshooting
- Run from the agent terminal: it needs `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN` (set automatically) to read the account email and diagnostics from the local language server.
  If the sandbox blocks localhost or googleapis.com, rerun the command outside the sandbox (this asks the user for approval).
- Needs only Python 3 standard library (Pillow optional for webp/bmp screenshots).
- HTTP 4xx/5xx or "could not discover the feedback backend": the key, product id and endpoint are NOT stored in the skill. They are read at runtime from the UI bundle that the running app serves (`http://$ANTIGRAVITY_LS_ADDRESS/main.js`, the `web:submit` code), with the last good values cached under the user's cache dir. If the app changes that code, update the regexes in `discover_backend()`, or set `ANTIGRAVITY_FEEDBACK_API_KEY` and `ANTIGRAVITY_FEEDBACK_PRODUCT_ID` manually.
- Each submission goes to Google and cannot be unsent. Use `--dry-run` when unsure.
