# Facebook Comment Moderator

AI-powered comment moderation for your Facebook Page.
Claude AI flags negative comments and sends you a notification asking:
**"Hi! This looks like a harsh comment — should we remove it?"**

## Files

```
fb_moderator/
├── server.py          # Main Flask app + webhook handler
├── notifications.py   # Push / email alerts
├── queue_manager.py   # Stores pending comments for review
├── requirements.txt
├── Procfile           # For Railway / Render deployment
└── .env.example       # Copy to .env and fill in your keys
```

---

## Setup (step by step)

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure your .env

```bash
cp .env.example .env
# Open .env and fill in your keys (see comments inside)
```

### 3. Deploy to Railway (free tier available)

1. Push this folder to a GitHub repo
2. Go to railway.app → New Project → Deploy from GitHub
3. Add your environment variables from .env in the Railway dashboard
4. Railway gives you a public URL like `https://your-app.railway.app`

**Alternative: Render.com** — same flow, also has a free tier.

### 4. Set up Facebook webhook

1. Go to developers.facebook.com → your App → Webhooks
2. Add a new subscription for **Page**
3. Callback URL: `https://your-app.railway.app/webhook`
4. Verify token: same value as `FB_VERIFY_TOKEN` in your .env
5. Subscribe to: `feed` (includes comments)

### 5. Set up push notifications (ntfy.sh — free, recommended)

1. Install the **ntfy** app on your phone (iOS / Android)
2. Pick a unique topic name, e.g. `my_page_moderator_abc123`
3. In the app: tap "+" → enter your topic name → subscribe
4. Set `NOTIFY_NTFY_TOPIC=my_page_moderator_abc123` in your .env
5. Done — you'll get push alerts with one-tap links to remove or keep

---

## How it works

```
Facebook comment posted
        │
        ▼
Your server receives webhook event
        │
        ▼
Claude AI analyzes sentiment (0–100% confidence)
        │
        ├─ >= 95% confidence ──► Auto-delete immediately
        │
        └─ < 95% confidence ───► Send you a notification:
                                  "Hi! This looks like a harsh comment.
                                   Should we remove it?"
                                        │
                                        ├─ Tap "Remove" ──► Deleted from Facebook
                                        └─ Tap "Keep"   ──► Left as-is
```

## Review queue

Visit `https://your-app.railway.app/review` in your browser to see
all pending comments and take action on them.

## Adjusting sensitivity

In your .env:
- `AUTO_DELETE_THRESHOLD=0.95` — only auto-delete at 95%+ confidence (default, safe)
- Lower this to 0.80 if you want more auto-deletes and fewer notifications
- Higher (e.g. 0.99) if you want almost everything to go through human review

---

## Local testing

```bash
# Start the server
python server.py

# In another terminal, simulate a Facebook comment webhook:
curl -X POST http://localhost:5000/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "entry": [{
      "changes": [{
        "value": {
          "item": "comment",
          "verb": "add",
          "comment_id": "test_123",
          "message": "This product is terrible, total scam!",
          "from": {"name": "Test User"}
        }
      }]
    }]
  }'

# Then visit http://localhost:5000/review to see it queued
```

Note: For local testing the signature check will fail unless you also send
the correct `X-Hub-Signature-256` header. Comment out the signature check
in server.py temporarily during local testing.
