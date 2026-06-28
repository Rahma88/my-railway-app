"""
notifications.py — sends you alerts when a comment needs review.

Supports two methods (configure in .env):
  1. Email via Gmail SMTP  (NOTIFY_EMAIL=your@gmail.com)
  2. ntfy.sh push          (NOTIFY_NTFY_TOPIC=your_topic_name)
     — free, no sign-up, works on iOS + Android + desktop
     Install the ntfy app → subscribe to your topic → done.
"""

import os
import smtplib
import logging
import requests
from email.mime.text import MIMEText

log = logging.getLogger(__name__)


def send_notification(title: str, body: str, comment_id: str = "", action: str = ""):
    """Route notification to whichever method(s) are configured."""
    sent = False

    # ── ntfy.sh push (recommended — free, instant, no setup) ─────────────────
    ntfy_topic = os.getenv("NOTIFY_NTFY_TOPIC")
    if ntfy_topic:
        try:
            dashboard_url = os.getenv("DASHBOARD_URL", "http://localhost:5000")
            resp = requests.post(
                f"https://ntfy.sh/{ntfy_topic}",
                data=body.encode("utf-8"),
                headers={
                    "Title":    title,
                    "Priority": "high" if action == "pending_review" else "default",
                    "Tags":     "warning,facebook" if action == "pending_review" else "white_check_mark",
                    "Click":    f"{dashboard_url}/review",
                    "Actions":  (
                        f"view, Review queue, {dashboard_url}/review; "
                        f"view, Remove now, {dashboard_url}/review/delete/{comment_id}"
                        if comment_id else ""
                    ),
                },
                timeout=5,
            )
            if resp.ok:
                log.info(f"ntfy notification sent to topic '{ntfy_topic}'")
                sent = True
            else:
                log.warning(f"ntfy failed: {resp.status_code} {resp.text}")
        except Exception as e:
            log.error(f"ntfy error: {e}")

    # ── Email via Gmail ───────────────────────────────────────────────────────
    notify_email = os.getenv("NOTIFY_EMAIL")
    gmail_user   = os.getenv("GMAIL_USER")
    gmail_pass   = os.getenv("GMAIL_APP_PASSWORD")  # use an App Password, not your real password
    if notify_email and gmail_user and gmail_pass:
        try:
            msg = MIMEText(body)
            msg["Subject"] = f"[FB Moderator] {title}"
            msg["From"]    = gmail_user
            msg["To"]      = notify_email
            with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
                smtp.login(gmail_user, gmail_pass)
                smtp.sendmail(gmail_user, notify_email, msg.as_string())
            log.info(f"Email notification sent to {notify_email}")
            sent = True
        except Exception as e:
            log.error(f"Email error: {e}")

    if not sent:
        log.warning("No notification method configured. Set NOTIFY_NTFY_TOPIC or NOTIFY_EMAIL in .env")
        log.info(f"[NOTIFICATION] {title}: {body[:120]}")
