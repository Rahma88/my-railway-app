"""
Facebook Comment Moderator — server.py
Receives Facebook webhook events, runs Claude AI sentiment check,
then sends you a notification asking if you want to remove the comment.
"""

import os
import hmac
import hashlib
import json
import logging
from flask import Flask, request, jsonify
import requests
import anthropic
from dotenv import load_dotenv
from notifications import send_notification
from queue_manager import add_to_queue, get_queue, resolve_comment

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

app = Flask(__name__)

# ── Config (set these in your .env file) ─────────────────────────────────────
FB_PAGE_ACCESS_TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
FB_VERIFY_TOKEN      = os.environ["FB_VERIFY_TOKEN"]       # any string you choose
FB_APP_SECRET        = os.environ["FB_APP_SECRET"]
ANTHROPIC_API_KEY    = os.environ["ANTHROPIC_API_KEY"]
AUTO_DELETE_THRESHOLD = float(os.getenv("AUTO_DELETE_THRESHOLD", "0.95"))  # 95% confidence

anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


# ── Webhook verification (Facebook calls this once when you save the webhook) ─
@app.route("/webhook", methods=["GET"])
def verify_webhook():
    mode      = request.args.get("hub.mode")
    token     = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")
    if mode == "subscribe" and token == FB_VERIFY_TOKEN:
        log.info("Webhook verified by Facebook")
        return challenge, 200
    return "Forbidden", 403


# ── Incoming events ───────────────────────────────────────────────────────────
@app.route("/webhook", methods=["POST"])
def receive_event():
    # Verify the request really came from Facebook
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_signature(request.data, signature):
        log.warning("Invalid signature — request ignored")
        return "Forbidden", 403

    data = request.get_json(silent=True) or {}
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            # We only care about comments on our posts
            if value.get("item") == "comment" and value.get("verb") == "add":
                handle_new_comment(value)
    return "OK", 200


def handle_new_comment(value: dict):
    comment_id   = value.get("comment_id") or value.get("id")
    comment_text = value.get("message", "")
    commenter    = value.get("from", {}).get("name", "Unknown user")

    if not comment_id or not comment_text:
        return

    log.info(f"New comment from {commenter}: {comment_text[:80]}")

    confidence, reason = analyze_comment(comment_text)
    log.info(f"AI verdict — confidence={confidence:.0%}, reason={reason}")

    if confidence >= AUTO_DELETE_THRESHOLD:
        # Very obvious: auto-delete and log it
        delete_comment(comment_id)
        log.info(f"Auto-deleted comment {comment_id} (confidence {confidence:.0%})")
        send_notification(
            title="Comment auto-removed",
            body=f"Removed a high-confidence ({confidence:.0%}) negative comment by {commenter}.",
            comment_id=comment_id,
            action="auto_deleted",
        )
    else:
        # Queue it for your review
        add_to_queue(comment_id, comment_text, commenter, confidence, reason)
        send_notification(
            title="Hi! This looks like a harsh comment 👀",
            body=(
                f'{commenter} said: "{comment_text[:120]}"\n\n'
                f"Confidence: {confidence:.0%} — {reason}\n"
                f"Should we remove it? Go to: {os.getenv('DASHBOARD_URL', 'http://localhost:5000')}/review"
            ),
            comment_id=comment_id,
            action="pending_review",
        )


# ── AI analysis ───────────────────────────────────────────────────────────────
def analyze_comment(text: str) -> tuple[float, str]:
    """
    Sends the comment to Claude and returns (confidence_score, short_reason).
    confidence_score is a float 0.0–1.0.
    """
    prompt = f"""You are a social media comment moderator. Analyze the following Facebook comment and decide if it is negative, harmful, or should be reviewed for removal.

Comment: "{text}"

Respond ONLY with valid JSON in this exact format (no extra text):
{{
  "is_negative": true or false,
  "confidence": 0.0 to 1.0,
  "reason": "one short sentence explaining why"
}}

Guidelines:
- Genuine criticism or feedback = low confidence (0.1–0.4)
- Rude or aggressive language = medium confidence (0.5–0.75)
- Personal attacks, slurs, spam, or fraud accusations = high confidence (0.8–1.0)
- Clearly positive or neutral = 0.0
"""
    try:
        response = anthropic_client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        result = json.loads(raw)
        confidence = float(result.get("confidence", 0))
        reason     = result.get("reason", "No reason provided")
        return confidence, reason
    except Exception as e:
        log.error(f"Claude API error: {e}")
        return 0.0, "Analysis failed"


# ── Facebook Graph API ────────────────────────────────────────────────────────
def delete_comment(comment_id: str) -> bool:
    url    = f"https://graph.facebook.com/v19.0/{comment_id}"
    params = {"access_token": FB_PAGE_ACCESS_TOKEN}
    resp   = requests.delete(url, params=params)
    if resp.ok:
        log.info(f"Deleted comment {comment_id}")
        return True
    log.error(f"Failed to delete {comment_id}: {resp.text}")
    return False


def hide_comment(comment_id: str) -> bool:
    """Hide is gentler than delete — the commenter can still see it."""
    url    = f"https://graph.facebook.com/v19.0/{comment_id}"
    params = {"access_token": FB_PAGE_ACCESS_TOKEN}
    data   = {"is_hidden": True}
    resp   = requests.post(url, params=params, json=data)
    return resp.ok


# ── Human review endpoints ────────────────────────────────────────────────────
@app.route("/review", methods=["GET"])
def review_page():
    """Simple HTML review page — open this URL in your browser."""
    items = get_queue()
    rows  = ""
    for item in items:
        rows += f"""
        <tr>
          <td>{item['commenter']}</td>
          <td>{item['text'][:100]}</td>
          <td>{item['confidence']:.0%}</td>
          <td>{item['reason']}</td>
          <td>
            <a href="/review/delete/{item['comment_id']}">🗑 Remove</a> &nbsp;
            <a href="/review/keep/{item['comment_id']}">✅ Keep</a>
          </td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html><head><title>Comment Review Queue</title>
<style>body{{font-family:sans-serif;padding:2rem;max-width:900px;margin:auto}}
table{{width:100%;border-collapse:collapse}}th,td{{padding:10px;border:1px solid #ddd;text-align:left}}
th{{background:#f5f5f5}}a{{margin-right:8px;text-decoration:none}}</style></head>
<body>
<h1>Comment Review Queue ({len(items)} pending)</h1>
<table><tr><th>User</th><th>Comment</th><th>Confidence</th><th>Reason</th><th>Action</th></tr>
{rows or '<tr><td colspan=5>No comments pending review 🎉</td></tr>'}
</table></body></html>"""
    return html


@app.route("/review/delete/<comment_id>")
def review_delete(comment_id):
    if delete_comment(comment_id):
        resolve_comment(comment_id, "deleted")
        return "✅ Comment removed from Facebook. <a href='/review'>Back to queue</a>"
    return "❌ Failed to delete. <a href='/review'>Back to queue</a>"


@app.route("/review/keep/<comment_id>")
def review_keep(comment_id):
    resolve_comment(comment_id, "kept")
    return "✅ Comment kept. <a href='/review'>Back to queue</a>"


# ── Security ──────────────────────────────────────────────────────────────────
def verify_signature(payload: bytes, signature: str) -> bool:
    if not signature.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        FB_APP_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
