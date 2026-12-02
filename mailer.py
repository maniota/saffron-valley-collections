"""Sends one email through Resend (https://resend.com). The only network write in the app.

Settings live in Streamlit Secrets, never in this public repo:

    [email]
    resend_api_key = "re_..."
    from = "Your Name <you@your-verified-domain.com>"
    test_mode = true                      # every email goes to test_recipient instead of the customer
    test_recipient = "you@your-verified-domain.com"
    login_alert_to = "you@example.com"    # optional: you're emailed whenever someone other than admin signs in

It sends email only: it can't move money or touch the books. The app lets only the admin send, one previewed
email at a time, after ticking a confirmation box.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request

RESEND_URL = "https://api.resend.com/emails"   # the only address this module ever writes to
EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[A-Za-z]{2,}$")


def config(st) -> dict:
    try:
        e = dict(st.secrets.get("email", {}))
    except Exception:
        e = {}
    return dict(key=str(e.get("resend_api_key", "")).strip(), sender=str(e.get("from", "")).strip(),
                test_mode=str(e.get("test_mode", True)).lower() not in ("false", "0", "no"),
                test_recipient=str(e.get("test_recipient", "")).strip())


def ready(cfg: dict) -> tuple[bool, str]:
    if not cfg["key"] or not cfg["sender"]:
        return False, "Email isn't set up: add resend_api_key and from under [email] in the app's Secrets."
    if cfg["test_mode"] and not EMAIL_RE.match(cfg["test_recipient"]):
        return False, "Test mode is on but test_recipient isn't a valid address."
    return True, ""


def recipient(cfg: dict, customer_email: str, test_to: str = "", customer_emails=()) -> str:
    """Test mode always wins: the customer's address is never used while it's on. The admin may send the test to
    another address of their own (test_to), but never to a customer's address; that returns ""."""
    if not cfg["test_mode"]:
        return customer_email.strip()
    addr = (test_to or cfg["test_recipient"]).strip()
    blocked = {e.strip().lower() for e in (*customer_emails, customer_email) if e and str(e).strip()}
    return "" if addr.lower() in blocked else addr


def send(cfg: dict, to: str, subject: str, text: str, html: str,
         attachments: list[tuple[str, bytes]] | None = None, timeout: int = 20) -> tuple[bool, str]:
    """POST one email to Resend. Returns (ok, message id or error)."""
    if not EMAIL_RE.match(to or ""):
        return False, "That isn't a valid email address."
    body = {"from": cfg["sender"], "to": [to], "subject": subject[:200], "text": text, "html": html}
    if attachments:
        body["attachments"] = [{"filename": n, "content": base64.b64encode(b).decode()} for n, b in attachments]
    req = urllib.request.Request(RESEND_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {cfg['key']}", "Content-Type": "application/json",
                                          "User-Agent": "saffron-valley-recon/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310: fixed https URL above
            return True, json.loads(r.read() or b"{}").get("id", "sent")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("message", "")
        except Exception:
            msg = ""
        return False, f"Resend refused it ({e.code}){': ' + msg if msg else ''}"
    except Exception as e:  # network trouble
        return False, f"Couldn't reach Resend ({type(e).__name__})."


def login_alert_to(st) -> str:
    """Where sign-in notices go ([email] login_alert_to in Secrets), or "" when they're off."""
    try:
        to = str(dict(st.secrets.get("email", {})).get("login_alert_to", "")).strip()
    except Exception:
        return ""
    return to if EMAIL_RE.match(to) else ""


def device(user_agent: str) -> str:
    """'Chrome on Mac' from a browser's user-agent string; nothing more precise is kept."""
    ua = user_agent or ""
    browser = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("CriOS", "Chrome"),
                                   ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "a browser")
    system = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
                                  ("Macintosh", "Mac"), ("Linux", "Linux")) if k in ua), "")
    return f"{browser} on {system}" if system else browser


def login_alert(cfg: dict, to: str, user: str, when: str, where: str = "") -> tuple[bool, str]:
    """One short notice to the app's owner that someone signed in. It goes to the owner's own address, so test mode
    (which protects customers) doesn't apply; it says who and when, and nothing about the data."""
    subject = f"Saffron Valley app: {user} signed in"
    text = (f"{user} signed in to the Saffron Valley collections app at {when} IST" + (f", using {where}" if where else "")
            + ".\n\nAn automatic notice from the app. You get one each time someone other than admin signs in.")
    html = (f"<p><b>{user}</b> signed in to the Saffron Valley collections app at {when} IST"
            + (f", using {where}" if where else "") + ".</p><p style='color:#6e6e73'>An automatic notice from the app. "
            "You get one each time someone other than admin signs in.</p>")
    return send(cfg, to, subject, text, html, timeout=10)
