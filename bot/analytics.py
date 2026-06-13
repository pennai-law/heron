"""Usage analytics and feedback tracking."""

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

from bot.course_config import get_config

DATA_DIR = Path(__file__).parent.parent / "data"
ANALYTICS_FILE = DATA_DIR / "analytics.json"
ARCHIVE_FILE = DATA_DIR / "analytics_archive.jsonl"

# Backstop for persistent archive-write failure (e.g. full/unavailable volume).
# Normally the live working set is capped at 1000 and the rest is archived. If
# archiving keeps failing, the live file would grow without bound. Past this many
# live rows with archiving STILL failing, drop the oldest unarchived rows to stay
# bounded — logged loudly, because at that point data is being lost.
ARCHIVE_FAIL_HARD_CAP = 5000

# Topic categories loaded from course config
_config = get_config()
CATEGORY_KEYWORDS = _config.categories


def categorize_question(question: str) -> str:
    """
    Categorize a question into a course topic area using keyword matching.

    Args:
        question: The user's question text

    Returns:
        Category name (one of the categories defined in course_config.yaml,
        or "General")
    """
    question_lower = question.lower()

    # Count matches for each category
    category_scores = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw.lower() in question_lower)
        if score > 0:
            category_scores[category] = score

    if not category_scores:
        return "General"

    # Return category with highest score
    return max(category_scores, key=category_scores.get)


def _load_analytics() -> dict:
    """Load analytics data."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if ANALYTICS_FILE.exists():
        with open(ANALYTICS_FILE) as f:
            return json.load(f)
    return {"queries": [], "feedback": {}}


def _save_analytics(data: dict):
    """Save analytics data."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(ANALYTICS_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _append_archive(entries: list) -> bool:
    """Append evicted query entries to the append-only archive.

    Returns True on success. On failure, returns False so the caller can
    keep the entries in the live file and retry next time (no data loss).
    """
    if not entries:
        return True
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(ARCHIVE_FILE, "a") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")
        return True
    except Exception as exc:
        print(f"Analytics archive append failed: {exc}")
        return False


def load_full_history(dedupe: bool = True) -> list:
    """Return every logged query: archived rows first, then the live window.

    Reads the append-only archive line by line (tolerating a missing file and
    skipping malformed lines), then appends the current in-file queries. Used
    for full-history export and offline analysis — NOT for live stats.

    log_query is concurrency-unsafe (unlocked read-modify-write, pre-existing),
    so under concurrent logging the same evicted row can be appended to the
    archive twice. Dedupe on (user_id, message_ts) — message_ts is the Slack ts
    of the triggering question and is unique per query. Rows with a missing or
    empty key component are always kept (never dropped), since they can't be
    keyed safely.
    """
    rows = []
    if ARCHIVE_FILE.exists():
        with open(ARCHIVE_FILE) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    rows.extend(_load_analytics().get("queries", []))

    if not dedupe:
        return rows

    seen = set()
    deduped = []
    for r in rows:
        key = (r.get("user_id"), r.get("message_ts"))
        if None in key or "" in key:
            deduped.append(r)  # can't key it safely (missing/empty) — never drop
            continue
        if key in seen:
            continue
        seen.add(key)
        deduped.append(r)
    return deduped


def purge_archive() -> int:
    """Delete the analytics archive entirely; return the number of rows removed.

    The explicit, deliberate deletion path for the permanent research record.
    reset_analytics does NOT touch the archive — this is the only function that
    does. Idempotent: returns 0 if there's no archive.
    """
    if not ARCHIVE_FILE.exists():
        return 0
    with open(ARCHIVE_FILE) as f:
        count = sum(1 for line in f if line.strip())
    ARCHIVE_FILE.unlink()
    return count


def log_query(
    user_id: str,
    question: str,
    channel_id: str,
    message_ts: str,
    chunks_retrieved: int,
    has_relevant: bool,
    model: str,
    in_thread: bool = False,
    category: str = None,
):
    """Log a query for analytics."""
    data = _load_analytics()

    # Auto-categorize if not provided
    if category is None:
        category = categorize_question(question)

    entry = {
        "timestamp": datetime.now().isoformat(),
        "user_id": user_id,
        "question": question[:200],  # Truncate for storage
        "channel_id": channel_id,
        "message_ts": message_ts,
        "chunks_retrieved": chunks_retrieved,
        "has_relevant": has_relevant,
        "model": model,
        "in_thread": in_thread,
        "category": category,
    }

    data["queries"].append(entry)

    # Keep only the last 1000 queries live (fast working set); archive the
    # rest to a durable append-only log before dropping them.
    if len(data["queries"]) > 1000:
        overflow = data["queries"][:-1000]
        if _append_archive(overflow):
            data["queries"] = data["queries"][-1000:]
        elif len(data["queries"]) > ARCHIVE_FAIL_HARD_CAP:
            # Archiving is persistently failing AND the buffer has blown past the
            # backstop. Drop oldest to stay bounded; log loudly — this loses data.
            dropped = len(data["queries"]) - 1000
            print(
                f"CRITICAL: analytics archive write failing; dropping {dropped} "
                f"unarchived rows to stay under cap ({ARCHIVE_FAIL_HARD_CAP})"
            )
            data["queries"] = data["queries"][-1000:]
        # else: archiving failed but still under cap — keep and retry next call.

    _save_analytics(data)


def log_feedback(message_ts: str, feedback_type: str, user_id: str):
    """
    Log feedback (reaction) on a bot response.

    Args:
        message_ts: Timestamp of the message that received feedback
        feedback_type: "positive" or "negative"
        user_id: User who gave feedback
    """
    data = _load_analytics()

    if message_ts not in data["feedback"]:
        data["feedback"][message_ts] = {
            "positive": 0,
            "negative": 0,
            "users": [],
        }

    data["feedback"][message_ts][feedback_type] += 1
    if user_id not in data["feedback"][message_ts]["users"]:
        data["feedback"][message_ts]["users"].append(user_id)

    _save_analytics(data)


def reset_analytics() -> dict:
    """
    Reset all analytics data.

    Returns:
        Summary of what was cleared.
    """
    data = _load_analytics()
    summary = {
        "queries_cleared": len(data.get("queries", [])),
        "feedback_cleared": len(data.get("feedback", {})),
    }

    # Reset to empty state
    _save_analytics({"queries": [], "feedback": {}})

    return summary


def check_rate_limit(user_id: str, limit_per_day: int = 50) -> Tuple[bool, int]:
    """
    Check if a user has exceeded their daily rate limit.

    Args:
        user_id: Slack user ID
        limit_per_day: Maximum queries allowed per 24 hours

    Returns:
        Tuple of (is_allowed, remaining_count)
        - is_allowed: True if user can make another query
        - remaining_count: Number of queries remaining today
    """
    data = _load_analytics()
    now = datetime.now()

    # Count queries from this user in the last 24 hours
    user_queries_today = 0
    for q in data["queries"]:
        if q.get("user_id") != user_id:
            continue
        try:
            ts = datetime.fromisoformat(q.get("timestamp", ""))
            if (now - ts).total_seconds() < 86400:
                user_queries_today += 1
        except Exception:
            pass

    remaining = max(0, limit_per_day - user_queries_today)
    is_allowed = user_queries_today < limit_per_day

    return is_allowed, remaining


def get_analytics_summary() -> dict:
    """Get a summary of analytics data."""
    data = _load_analytics()

    total_queries = len(data["queries"])
    if total_queries == 0:
        return {
            "total_queries": 0,
            "queries_with_results": 0,
            "queries_without_results": 0,
            "unique_users": 0,
            "positive_feedback": 0,
            "negative_feedback": 0,
            "thread_queries": 0,
            "queries_last_24h": 0,
            "categories": {},
        }

    queries_with_results = sum(1 for q in data["queries"] if q.get("has_relevant", False))
    unique_users = len(set(q.get("user_id", "") for q in data["queries"]))
    thread_queries = sum(1 for q in data["queries"] if q.get("in_thread", False))

    positive = sum(f.get("positive", 0) for f in data["feedback"].values())
    negative = sum(f.get("negative", 0) for f in data["feedback"].values())

    # Get queries from last 24 hours
    now = datetime.now()
    recent_queries = 0
    for q in data["queries"]:
        try:
            ts = datetime.fromisoformat(q.get("timestamp", ""))
            if (now - ts).total_seconds() < 86400:
                recent_queries += 1
        except Exception:
            pass

    # Count categories
    categories = Counter(q.get("category", "General") for q in data["queries"])

    return {
        "total_queries": total_queries,
        "queries_with_results": queries_with_results,
        "queries_without_results": total_queries - queries_with_results,
        "unique_users": unique_users,
        "positive_feedback": positive,
        "negative_feedback": negative,
        "thread_queries": thread_queries,
        "queries_last_24h": recent_queries,
        "categories": dict(categories),
    }
