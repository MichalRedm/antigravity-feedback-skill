#!/usr/bin/env python3
"""Submit feedback to the Antigravity team exactly like the in-app "Give Feedback" form.

Replicates (Antigravity hub 2.43.0) the request the settings > "Give Feedback" page
sends: an HTTPS POST of JSON to Google's Listnr feedback backend
(feedback-pa.googleapis.com), optionally with a gzip'd/redacted diagnostics
attachment and a screenshot. Standard library only.

Examples:
  python submit_feedback.py --type feature-request --description-file desc.md
  python submit_feedback.py --type bug-report --description "..." --steps "1. ..." --screenshot shot.png
  python submit_feedback.py --type general-feedback --description "..." --no-logs --dry-run
"""
import argparse, base64, gzip, json, os, re, struct, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

# NOTE: the Listnr API key, product id and endpoint are deliberately NOT stored in this repo.
# They are discovered at runtime from the UI bundle that the user's own running Antigravity serves
# (see discover_backend()), so they always match the installed version.
TYPES = {  # bucket id (sent as `bucket`) -> display name (sent as productSpecificData.feedbackType)
    "bug-report": "Bug Report",
    "feature-request": "Feature Request",
    "auth-and-billing": "Auth and Billing",
    "remote-control-issue": "Remote Control Issue",
    "general-feedback": "General Feedback",
}
MIN_DESC, MIN_STEPS, MAX_SHOT_BYTES = 10, 5, 10_000_000


# ------------------------- backend discovery (key / product id) -------------------------
_KEY_RX = re.compile(r"AIza[0-9A-Za-z_\-]{35}")
_URL_RX = re.compile(r"(https://[a-z0-9.\-]+/v1/feedback/products/)\$\{[^}]+\}/web:submit\?key=(AIza[0-9A-Za-z_\-]{35})")
_PID_RX = re.compile(r"listnrProductId\?\?\"(\d+)\"")          # the form's default: H?.listnrProductId??"<id>"
_PID_FALLBACK_RX = re.compile(r"listnrProductId:\"(\d+)\",ideName:\"antigravity")


def _cache_path():
    base = (os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
            or os.path.join(os.path.expanduser("~"), ".cache"))
    return os.path.join(base, "antigravity-feedback-skill", "backend.json")


def discover_backend():
    """Return {'url_base','key','product_id','source'}.
    Order: env override -> live UI bundle served by the local language server -> last cached discovery."""
    k, p = os.environ.get("ANTIGRAVITY_FEEDBACK_API_KEY"), os.environ.get("ANTIGRAVITY_FEEDBACK_PRODUCT_ID")
    if k and p:
        return {"url_base": "https://feedback-pa.googleapis.com/v1/feedback/products/", "key": k,
                "product_id": p, "source": "environment"}
    err = None
    try:
        addr, tok = os.environ["ANTIGRAVITY_LS_ADDRESS"], os.environ["ANTIGRAVITY_CSRF_TOKEN"]
        hdr = {"x-antigravity-csrf-token": tok}
        def get(path):
            return urllib.request.urlopen(urllib.request.Request(f"http://{addr}{path}", headers=hdr),
                                          timeout=60).read().decode("utf-8", "replace")
        html = get("/")
        scripts = re.findall(r'<script[^>]+src="(/[^"]+\.js[^"]*)"', html) or ["/main.js"]
        for s in sorted(scripts, key=lambda s: "main" not in s):      # main bundle first
            js = get(s)
            um, pm = _URL_RX.search(js), (_PID_RX.search(js) or _PID_FALLBACK_RX.search(js))
            if um and pm:
                found = {"url_base": um.group(1), "key": um.group(2), "product_id": pm.group(1), "source": "live UI bundle"}
                try:
                    os.makedirs(os.path.dirname(_cache_path()), exist_ok=True)
                    json.dump({**found, "version": app_version()}, open(_cache_path(), "w"))
                except OSError:
                    pass
                return found
        err = "feedback submit code not found in the UI bundle (the app may have changed it)"
    except Exception as e:
        err = str(e)
    try:
        c = json.load(open(_cache_path()))
        print(f"warning: live discovery failed ({err}); using cached values from app {c.get('version')}", file=sys.stderr)
        return {**c, "source": "cache"}
    except Exception:
        sys.exit(f"error: could not discover the feedback backend ({err}).\n"
                 "Run inside an Antigravity agent terminal, or set ANTIGRAVITY_FEEDBACK_API_KEY and "
                 "ANTIGRAVITY_FEEDBACK_PRODUCT_ID.")


def product_name():
    try:
        html = urllib.request.urlopen(urllib.request.Request(
            f"http://{os.environ['ANTIGRAVITY_LS_ADDRESS']}/"), timeout=10).read().decode()
        return re.search(r'"productName":"([^"]+)"', html).group(1)
    except Exception:
        return "antigravity"


# ------------------------------- local language server -------------------------------
def ls_rpc(method, body=None, timeout=60):
    addr, tok = os.environ.get("ANTIGRAVITY_LS_ADDRESS"), os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if not addr or not tok:
        raise RuntimeError("ANTIGRAVITY_LS_ADDRESS / ANTIGRAVITY_CSRF_TOKEN not set (run from the agent terminal)")
    req = urllib.request.Request(
        f"http://{addr}/exa.language_server_pb.LanguageServerService/{method}",
        data=json.dumps(body or {}).encode(), method="POST",
        headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1",
                 "x-antigravity-csrf-token": tok})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace"))


def app_version():
    v = os.environ.get("ANTIGRAVITY_LS_VERSION", "")      # e.g. "hub-2.43.0"
    try:
        html = urllib.request.urlopen(f"http://{os.environ['ANTIGRAVITY_LS_ADDRESS']}/", timeout=10).read().decode()
        m = re.search(r'"appVersion":"([^"]+)"', html)
        if m:
            return m.group(1)
    except Exception:
        pass
    return re.sub(r"^[a-z]+-", "", v) or "unknown"


def user_email():
    try:
        return ls_rpc("GetUserStatus", timeout=30).get("userStatus", {}).get("email", "") or ""
    except Exception as e:
        print(f"warning: could not read account email ({e})", file=sys.stderr)
        return ""


# ------------------- redaction (port of the app's DNc/ENc functions) -------------------
_R = [
    (re.compile(r"((?:--?)?\b(?:csrf[_-]?token|access[_-]?token|refresh[_-]?token|id[_-]?token|token|api[_-]?key|key|password|passwd|secret|cookie)\s*[=:]\s*)[^\s&\"']+", re.I), r"\1[REDACTED]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.I), "Bearer [REDACTED]"),
    (re.compile(r"(--?(?:add[_-]dir|workspace|cwd|project)\s*[=:]\s*)[^\s\"']+", re.I), r"\1[REDACTED]"),
    (re.compile(r"((?:--?)?\b(?:trajectory[_-]?id|cascade[_-]?id|google[_-]?agent[_-]?id)\s*[=:]\s*)[^\s&\"',}]+", re.I), r"\1[REDACTED]"),
]
_USER_PATH = re.compile(r"(?:[A-Za-z](?::|%3A)[\\/]Users|/Users|/home|/usr/local/google/home)[\\/][^\\/:\s'\"]+", re.I)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IPV4 = re.compile(r"\b(\d{1,3})(?:\.\d{1,3}){3}(?::\d+)?\b")
_ID_KEYS = {"trajectoryId", "cascadeId", "googleAgentId", "summary"}


def redact_str(s):
    for rx, rep in _R:
        s = rx.sub(rep, s)
    s = _USER_PATH.sub("~", s)
    s = _EMAIL.sub("[REDACTED]", s)
    return _IPV4.sub(lambda m: m.group(0) if m.group(0).startswith(("127.", "0.0.0.0")) else "[REDACTED]", s)


def redact(o):
    if isinstance(o, str):
        return redact_str(o)
    if isinstance(o, list):
        return [redact(x) for x in o]
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            nk = redact_str(k)
            out[nk] = ("[REDACTED]" if v else "") if (k in _ID_KEYS and isinstance(v, str)) else redact(v)
        return out
    return o


# ------------------------------------ diagnostics ------------------------------------
def build_diagnostics():
    """Same shape as the app's getDiagnostics(): systemInfo, languageServerLogs, recentTrajectories, ..."""
    diag = {"systemInfo": {"userAgent": "Antigravity agent feedback skill (submit_feedback.py)",
                           "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}}
    try:
        diag["languageServerLogs"] = ls_rpc("GetDebugDiagnostics").get("languageServerDiagnostics")
    except Exception as e:
        print(f"warning: language server diagnostics unavailable ({e})", file=sys.stderr)
    try:
        ts = ls_rpc("GetAllCascadeTrajectories").get("trajectorySummaries", {})
        rec = [{"cascadeId": cid, "trajectoryId": t.get("trajectoryId"), "summary": t.get("summary"),
                "lastStepIndex": t.get("stepCount"), "lastModifiedTime": t.get("lastModifiedTime", "")}
               for cid, t in ts.items()]
        diag["recentTrajectories"] = sorted(rec, key=lambda r: r["lastModifiedTime"], reverse=True)[:10]
    except Exception as e:
        print(f"warning: trajectory list unavailable ({e})", file=sys.stderr)
    # The app also sends the Electron main log; best effort, last 2000 lines.
    for p in (os.path.join(os.environ.get("APPDATA", ""), "Antigravity", "logs", "main.log"),
              os.path.expanduser("~/Library/Logs/Antigravity/main.log"),
              os.path.expanduser("~/.config/Antigravity/logs/main.log")):
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                diag["electronLogs"] = f.read().strip().split("\n")[-2000:]
            break
    return diag


def diagnostics_attachment():
    raw = json.dumps(redact(build_diagnostics())).encode()
    return [{"name": "diagnostics.json.gz", "mimeType": "application/gzip",
             "data": base64.b64encode(gzip.compress(raw)).decode()}], len(raw)


# ------------------------------------- screenshot -------------------------------------
def image_info(path):
    with open(path, "rb") as f:
        b = f.read()
    mime, w, h = None, 0, 0
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        mime, (w, h) = "image/png", struct.unpack(">II", b[16:24])
    elif b[:3] == b"\xff\xd8\xff":
        mime, i = "image/jpeg", 2
        while i < len(b) - 9:
            if b[i] != 0xFF:
                i += 1; continue
            mk = b[i + 1]
            if mk in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", b[i + 5:i + 9]); break
            i += 2 + struct.unpack(">H", b[i + 2:i + 4])[0]
    elif b[:6] in (b"GIF87a", b"GIF89a"):
        mime, (w, h) = "image/gif", struct.unpack("<HH", b[6:10])
    else:
        try:
            from PIL import Image  # optional, for webp/bmp/etc.
            im = Image.open(path); w, h = im.size; mime = Image.MIME.get(im.format, "image/png")
        except Exception:
            raise SystemExit(f"error: unsupported/unreadable image: {path}")
    if len(b) > MAX_SHOT_BYTES:
        raise SystemExit(f"error: screenshot is {len(b)} bytes; the form rejects files over {MAX_SHOT_BYTES}")
    return {"mimeType": mime, "dimensions": {"width": w, "height": h}, "base64Content": base64.b64encode(b).decode()}


# --------------------------------------- main ---------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--type", required=True, choices=list(TYPES))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--description"); g.add_argument("--description-file")
    s = ap.add_mutually_exclusive_group()
    s.add_argument("--steps", help="Steps to reproduce (required for bug-report)"); s.add_argument("--steps-file")
    ap.add_argument("--screenshot", help="path to an image (<= 10 MB)")
    ap.add_argument("--no-logs", action="store_true", help="do NOT attach Antigravity server logs (form default: attached)")
    ap.add_argument("--anonymous", action="store_true", help="do not send the account email (only allowed with --no-logs, like the form)")
    ap.add_argument("--dry-run", action="store_true", help="build the payload and print a summary; send nothing")
    ap.add_argument("--save-payload", help="write the full JSON payload to this path")
    a = ap.parse_args()

    rd = lambda p: open(p, encoding="utf-8").read()
    desc = (a.description if a.description is not None else rd(a.description_file)).strip()
    steps = (a.steps if a.steps is not None else rd(a.steps_file) if a.steps_file else "").strip()
    if len(desc) < MIN_DESC:
        sys.exit(f"error: description must be at least {MIN_DESC} characters")
    if a.type == "bug-report" and len(steps) < MIN_STEPS:
        sys.exit(f"error: bug-report requires --steps (at least {MIN_STEPS} characters)")
    if a.anonymous and not a.no_logs:
        sys.exit("error: logs can only be attached together with the account email (form behaviour); add --no-logs")

    version, email = app_version(), user_email()
    send_email = not a.anonymous
    ide_name = product_name()
    be = discover_backend()
    # description text, assembled exactly like the form does
    text = desc + f"\n\nIDE Name: {ide_name}"
    text += f"\nIs Google User Reported: {email.endswith('@google.com')}"
    if a.type == "bug-report" and steps:
        text += f"\n\nSteps to Reproduce:\n{steps}"
    text += "\n\nSubmitted-By: Antigravity agent via the antigravity-feedback skill, on behalf of the user."

    binary, diag_bytes = (None, 0) if a.no_logs else diagnostics_attachment()
    common = {"description": text, "productVersion": version,
              "productSpecificData": [{"key": "ideName", "value": ide_name, "type": 1},
                                      {"key": "ideVersion", "value": version, "type": 1},
                                      {"key": "feedbackType", "value": TYPES[a.type], "type": 1},
                                      {"key": "userEmail", "value": email if send_email else "", "type": 1}],
              "userEmail": email if send_email else ""}
    if binary:
        common["productSpecificBinaryData"] = binary
    fb = {"productId": be["product_id"], "bucket": a.type, "commonData": common,
          "webData": {"navigator": {"userAgent": "Antigravity/%s (agent feedback skill)" % version},
                      "url": "http://%s/" % os.environ.get("ANTIGRAVITY_LS_ADDRESS", "localhost")}}
    if a.screenshot:
        fb["screenshot"] = image_info(a.screenshot)
    payload = {"feedback": fb}
    body = json.dumps(payload)

    if a.save_payload:
        open(a.save_payload, "w", encoding="utf-8").write(body)
    print(f"type={a.type} ({TYPES[a.type]}) version={version} email={'sent' if send_email and email else 'omitted'} "
          f"logs={'%d bytes (gzip+redacted)' % diag_bytes if binary else 'no'} "
          f"screenshot={'yes' if a.screenshot else 'no'} body={len(body)} bytes "
          f"backend={be['source']} product_id={be['product_id']} key=...{be['key'][-4:]}")
    if a.dry_run:
        print("--- description as it will be sent ---\n" + text)
        print("dry-run: nothing sent"); return

    url = f"{be['url_base']}{urllib.parse.quote(be['product_id'], safe='')}/web:submit?key={be['key']}"
    req = urllib.request.Request(url, data=body.encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Goog-Api-Key": be["key"]})
    try:
        r = urllib.request.urlopen(req, timeout=120)
        print(f"HTTP {r.status} - feedback submitted. Response: {r.read().decode()[:300]}")
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code} - submit FAILED: {e.read().decode()[:500]}")
    except Exception as e:
        sys.exit(f"submit FAILED: {e}")


if __name__ == "__main__":
    main()
