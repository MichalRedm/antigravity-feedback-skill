# antigravity-feedback

An agent skill that lets the [Google Antigravity](https://antigravity.google) agent submit feedback to the Antigravity team by itself, exactly like **Settings > Give Feedback**. It supports all five types: Bug Report, Feature Request, Auth and Billing, Remote Control Issue and General Feedback.

The agent knows each form's format, and it can file a bug report on its own when it notices a defect in the harness. You no longer paste form screenshots and copy text into fields.

## How it works

The in-app form POSTs JSON straight to Google's Listnr feedback backend (`feedback-pa.googleapis.com`). `antigravity-feedback/scripts/submit_feedback.py` reproduces that request using only the Python standard library:

- field validation and text assembly as in the form
- optional screenshot (up to 10 MB)
- optional gzipped diagnostics, built from local language-server RPCs and redacted (tokens, emails, home paths, IPs, conversation IDs)

Details of the request and every form field are in [form-spec.md](antigravity-feedback/references/form-spec.md).

## Install

Copy the `antigravity-feedback` folder into your global skills directory (for example `~/.gemini/config/skills/`).

## Usage

The agent runs this itself. By hand, from an Antigravity agent terminal (it needs `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN`):

```powershell
python antigravity-feedback/scripts/submit_feedback.py --type feature-request --description-file d.md --no-logs --dry-run
python antigravity-feedback/scripts/submit_feedback.py --type bug-report --description-file d.md --steps-file s.md --screenshot shot.png
```

Options: `--no-logs`, `--anonymous` (requires `--no-logs`), `--screenshot`, `--dry-run`, `--save-payload`.

## Caveats

- This is an unofficial replica of the form, last verified on Antigravity 2.43.1. It may break if Google changes the form or backend.
- Uses a public client key that every Antigravity install ships in its UI. The skill reads the key and product id at runtime from your own running app, so nothing is hardcoded here.
- Submissions go to Google and cannot be unsent. Use `--dry-run` first.
- Not affiliated with Google.

## License

MIT
