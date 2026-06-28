"""
queue_manager.py — stores flagged comments in a local JSON file
while they wait for your review decision.

For production with multiple workers, swap the JSON file for a
small SQLite or Redis store. For a single-server setup this is fine.
"""

import json
import os
import threading
from datetime import datetime

QUEUE_FILE = os.getenv("QUEUE_FILE", "queue.json")
_lock = threading.Lock()


def _load() -> list:
    if not os.path.exists(QUEUE_FILE):
        return []
    with open(QUEUE_FILE, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def _save(queue: list):
    with open(QUEUE_FILE, "w") as f:
        json.dump(queue, f, indent=2)


def add_to_queue(comment_id: str, text: str, commenter: str, confidence: float, reason: str):
    with _lock:
        queue = _load()
        # Avoid duplicates
        if any(item["comment_id"] == comment_id for item in queue):
            return
        queue.append({
            "comment_id": comment_id,
            "text":       text,
            "commenter":  commenter,
            "confidence": confidence,
            "reason":     reason,
            "status":     "pending",
            "flagged_at": datetime.utcnow().isoformat(),
        })
        _save(queue)


def get_queue(status: str = "pending") -> list:
    with _lock:
        return [item for item in _load() if item.get("status") == status]


def resolve_comment(comment_id: str, resolution: str):
    """Mark a comment as 'deleted' or 'kept'."""
    with _lock:
        queue = _load()
        for item in queue:
            if item["comment_id"] == comment_id:
                item["status"]      = resolution
                item["resolved_at"] = datetime.utcnow().isoformat()
                break
        _save(queue)


def get_stats() -> dict:
    with _lock:
        queue = _load()
        return {
            "pending": sum(1 for i in queue if i["status"] == "pending"),
            "deleted": sum(1 for i in queue if i["status"] == "deleted"),
            "kept":    sum(1 for i in queue if i["status"] == "kept"),
            "total":   len(queue),
        }
