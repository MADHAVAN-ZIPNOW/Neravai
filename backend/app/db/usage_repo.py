"""Usage events for the per-user usage dashboard. Writing an event must never break the request that caused it."""
import logging
from datetime import date
from typing import Optional

from app.db.connection import db

log = logging.getLogger("app.usage")

EVENT_FEATURE = {
    "question_asked": "qa",
    "petition_generated": "petition",
    "document_used": "search",
    "voice_session": "voice",
}
# Fixed phrases only: a question or a document name can hold client details, so they are never stored here.
LABELS = {
    "question_asked": "Asked a question",
    "petition_generated": "Generated a petition",
    "document_used": "Viewed a document",
    "voice_session": "Used Voice Assistant",
}


def daily_counts(username: str, since: date, until: Optional[date] = None, feature: Optional[str] = None) -> list[tuple]:
    """(event_type, feature, day, count, seconds) per day, in UTC, from `since` to `until`. Only this user's events."""
    with db() as conn:
        rows = conn.execute(
            "SELECT event_type, feature, (created_at AT TIME ZONE 'UTC')::date AS day, count(*) AS n, "
            "COALESCE(sum(duration_seconds), 0) AS secs FROM usage_events "
            "WHERE username = %s AND (created_at AT TIME ZONE 'UTC')::date >= %s "
            "AND (%s::date IS NULL OR (created_at AT TIME ZONE 'UTC')::date <= %s::date) "
            "AND (%s::text IS NULL OR feature = %s::text) GROUP BY 1, 2, 3",
            (username, since, until, until, feature, feature),
        ).fetchall()
    return [(r["event_type"], r["feature"], r["day"], int(r["n"]), int(r["secs"])) for r in rows]


def recent_events(username: str, limit: int = 10, feature: Optional[str] = None) -> list[dict]:
    with db() as conn:
        return conn.execute(
            "SELECT id, event_type, label, created_at FROM usage_events WHERE username = %s "
            "AND (%s::text IS NULL OR feature = %s::text) ORDER BY created_at DESC, id DESC LIMIT %s",
            (username, feature, feature, limit),
        ).fetchall()


EXTRA_LABELS = {"document_used": ("Uploaded a document", "Asked about an uploaded document")}  # fixed phrases for chat uploads


def record_event(username: str, event_type: str, duration_seconds: Optional[int] = None, label: Optional[str] = None) -> None:
    """Best effort: any failure (database down, table not migrated yet) is logged and swallowed."""
    feature = EVENT_FEATURE.get(event_type)
    if feature is None:
        log.error("unknown usage event type: %s", event_type)
        return
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO usage_events (username, event_type, feature, duration_seconds, label) VALUES (%s, %s, %s, %s, %s)",
                (username, event_type, feature, duration_seconds, label if label in EXTRA_LABELS.get(event_type, ()) else LABELS[event_type]),
            )
    except Exception as exc:  # noqa: BLE001 - tracking is optional; the user's action already succeeded
        log.warning("could not record usage event %s: %s", event_type, type(exc).__name__)
