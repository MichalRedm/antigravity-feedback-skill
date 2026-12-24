# Antigravity "Give Feedback" form: full specification

Source of truth: the 5 form screenshots (Antigravity hub 2.43.0, Settings > Give Feedback) plus the form's own
code in the app bundle (`main.js`). The script `scripts/submit_feedback.py` reproduces this form 1:1.

## How the form really submits (reverse-engineered)

No local RPC is involved. The renderer builds a JSON body and POSTs it **directly to Google's Listnr feedback backend**:

```
POST https://feedback-pa.googleapis.com/v1/feedback/products/5372208/web:submit?key=<API_KEY>
Content-Type: application/json
X-Goog-Api-Key: <API_KEY>          # public key embedded in the UI, same as the ?key= param
```

```jsonc
{ "feedback": {
    "productId": "5372208",                       // default for the desktop app and Antigravity IDE (ideName "antigravity-ide"); the VS Code extension uses 5398468
    "bucket": "bug-report",                       // one of the 5 ids below
    "commonData": {
      "description": "<text> \n\nIDE Name: antigravity\nIs Google User Reported: false\n\nSteps to Reproduce:\n<steps>",
      "productVersion": "2.43.0",
      "productSpecificData": [                    // all type:1 (string)
        {"key":"ideName","value":"antigravity","type":1},
        {"key":"ideVersion","value":"2.43.0","type":1},
        {"key":"feedbackType","value":"Bug Report","type":1},      // display name, not the bucket id
        {"key":"userEmail","value":"<email or empty>","type":1} ],
      "productSpecificBinaryData": [              // only when "Attach Antigravity server logs" is on
        {"name":"diagnostics.json.gz","mimeType":"application/gzip","data":"<base64 of gzip of redacted JSON>"} ],
      "userEmail": "<email or empty>" },
    "webData": { "navigator": {"userAgent":"..."}, "url": "<page url>" },
    "screenshot": { "mimeType":"image/png", "dimensions":{"width":W,"height":H}, "base64Content":"<base64>" }   // optional
} }
```
HTTP 200 = accepted. Any other status = the form shows an error toast.

### Diagnostics attachment (`diagnostics.json.gz`)
JSON built by the UI's `getDiagnostics()`: `systemInfo{userAgent,timestamp}`, `languageServerLogs` (from the local LS RPC
`LanguageServerService/GetDebugDiagnostics` -> `languageServerDiagnostics`), `recentTrajectories` (10 newest from
`GetAllCascadeTrajectories`: cascadeId, trajectoryId, summary, lastStepIndex, lastModifiedTime), `electronLogs`
(main-process log lines), `hostDiagnostics`, `agentWindowConsoleLogs`. It is **redacted before upload** (tokens/keys/passwords/
cookies, Bearer tokens, `--workspace/--cwd/--project` values, trajectory/cascade ids and `summary`, e-mail addresses, home
directories -> `~`, non-loopback IPv4s) and gzip'd. The script ports this redaction.

## Fields and rules (all 5 types)

| Element | Rule |
|---|---|
| Feedback Type | radio; exactly one of the 5 below. Default in UI: Bug Report |
| Description | textarea, **>= 10 characters** after trim (else "Please provide a more detailed description (at least 10 characters).") |
| Steps to Reproduce | **Bug Report only**, textarea, **>= 5 characters** required (placeholder "Please list the steps to reproduce the issue") |
| Attach a screenshot (optional) | any `image/*`, **<= 10,000,000 bytes**; sent as base64 + width/height |
| Attach Antigravity server logs | checkbox, **checked by default**. While checked, "Send feedback as" is forced on and disabled |
| Send feedback as <account email> | checkbox, checked by default (only shown if signed in). Unchecking sends empty `userEmail`; allowed only when logs are unchecked |
| Submit | disabled until validation passes, a screenshot over 10 MB is not attached, and no submit is in flight |
| Footer | "Visit Legal Help to ask for content changes for legal reasons." (https://support.google.com/legal/troubleshooter/1114905) |
| Google-internal users | additionally see a chat-space card (https://chat.google.com/room/AAQAN-vNGWg) |

## The five feedback types

### 1. Bug Report  (`bug-report`, display "Bug Report")
- Prompt: "Please describe the issue in detail. The more actionable your feedback, the quicker our team can address your request. Some helpful information includes:"
  - Steps to reproduce the issue / Expected behavior / Actual behavior / Any error messages / Any relevant information
- Description placeholder: "Describe the bug you encountered..."
- Extra required field: **Steps to Reproduce** (placeholder "Please list the steps to reproduce the issue")
- Screenshot + logs + email options available.

### 2. Feature Request  (`feature-request`, "Feature Request")
- Prompt: "Please describe the feature you'd like to see. The more detailed the requirements, the easier it will be for our team to incorporate your ideas. Some helpful information includes:"
  - What is missing in your workflow / What you would like to see to address this gap in your workflow / How this feature would help you and other users
- Placeholder: "Describe the feature you would like to see..."

### 3. Auth and Billing  (`auth-and-billing`, "Auth and Billing")
- Prompt: "Please describe your auth or billing issue. More details will help our support team resolve your issue quicker. Some helpful information includes:"
  - What quota or feature is being incorrectly limited / What functionality you expect your account tier to have available that is missing / Any error messages seen when trying to log in
- Placeholder: "Describe your auth or billing issue..."

### 4. Remote Control Issue  (`remote-control-issue`, "Remote Control Issue")
- Prompt: "Use this form if you cannot connect to Remote Control. If your instance is already connected and you are experiencing issues in the browser, report directly from the Remote Control web page so that relevant logs are included. Some helpful information includes:"
  - Whether it never connects or is intermittent/flaky / Did restarting the desktop app help?
- Placeholder: "Describe your Remote Control issue..."

### 5. General Feedback  (`general-feedback`, "General Feedback")
- Prompt: "For any feedback that does not fit into the above categories."
- Placeholder: "Enter your feedback here..."

## What "good" looks like per type (guidance for the agent)
- **Bug Report**: Description = one-line summary, then Expected vs Actual behavior, verbatim error messages, and context (OS, model, which tool/feature, how often). Steps = numbered, minimal, reproducible.
- **Feature Request**: the three bullets from the prompt as short sections (Missing in workflow / Desired solution / Benefit).
- **Auth and Billing**: plan/tier, which quota or feature is wrong, exact error text at login. Never include tokens or passwords.
- **Remote Control Issue**: never connects vs flaky, whether restarting the desktop app helped, what was tried.
- **General Feedback**: concise, concrete, one topic.
