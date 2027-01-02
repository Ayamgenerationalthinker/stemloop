"""Sending email (password-reset links) through Resend.

Off until two secrets are set: RESEND_API_KEY and MAIL_FROM (an address on a domain verified
in Resend, e.g. "Tunewell <hello@tunewell.app>"). While off, the app tells people to write to
SUPPORT_EMAIL instead.
"""
import json
import os
import urllib.parse
import urllib.request
from html import escape


def enabled():
    return bool(os.environ.get("RESEND_API_KEY", "").strip() not in ("", "none")
                and os.environ.get("MAIL_FROM", "").strip() not in ("", "none"))


def send(to, subject, text, html=None):
    body = {"from": os.environ["MAIL_FROM"].strip(), "to": [to], "subject": subject, "text": text}
    if html:
        body["html"] = html
    req = urllib.request.Request(
        "https://api.resend.com/emails", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY'].strip()}",
                 "Content-Type": "application/json", "User-Agent": "Tunewell/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status < 300


def reset_email(name, link):
    text = (f"Hi {name},\n\nSomeone (hopefully you) asked to reset your Tunewell password. "
            f"Open this link within 30 minutes to choose a new one:\n\n{link}\n\n"
            "If you didn't ask, ignore this email. Your password stays the same.\n\nTunewell")
    html = (f"<p>Hi {escape(name)},</p><p>Someone (hopefully you) asked to reset your Tunewell password. "
            f"Open this link within 30 minutes to choose a new one:</p>"
            f"<p><a href=\"{escape(link)}\">Choose a new password</a></p>"
            "<p>If you didn't ask, ignore this email. Your password stays the same.</p><p>Tunewell</p>")
    return text, html


SITE = os.environ.get("SITE_URL", "https://princefiebor10--stemloop-web.us-east.modal.run")


def forward(to, msg):
    """Send a Contact-page message to the inbox `to` (from the SUPPORT_EMAIL secret). With Resend set
    up it goes through Resend; until then through FormSubmit, which needs no account: the very first
    message asks the inbox to confirm once. Returns True when the service accepted it."""
    subject = f"Tunewell: {msg['topic']} from {msg['name']}"
    text = (f"{msg['message']}\n\n---\nFrom: {msg['name']} <{msg['email']}>\nTopic: {msg['topic']}\n"
            f"Signed in as: {msg.get('account') or 'not signed in'}\n\nReply to this email to answer them.")
    if enabled():
        body = {"from": os.environ["MAIL_FROM"].strip(), "to": [to], "subject": subject, "text": text,
                "reply_to": msg["email"]}
        req = urllib.request.Request("https://api.resend.com/emails", data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY'].strip()}",
                                              "Content-Type": "application/json", "User-Agent": "Tunewell/1.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status < 300
    body = {"name": msg["name"], "email": msg["email"], "topic": msg["topic"], "message": msg["message"],
            "account": msg.get("account") or "not signed in",
            "_subject": subject, "_replyto": msg["email"], "_template": "table", "_captcha": "false"}
    req = urllib.request.Request("https://formsubmit.co/ajax/" + urllib.parse.quote(to), data=json.dumps(body).encode(),
                                 method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "Origin": SITE, "Referer": SITE + "/contact", "User-Agent": "Tunewell/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read() or b"{}")
        return str(data.get("success")).lower() == "true"
