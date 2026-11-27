"""Turns a user's usage events into the numbers the usage dashboard shows. Pure functions: no database here."""
from datetime import date, datetime, timedelta
from typing import Iterable

RANGE_DAYS = {"7d": 7, "30d": 30, "90d": 90}
SPARK_POINTS = 12

KPI_LABELS = {
    "questions": "Questions Asked",
    "petitions": "Petitions Generated",
    "voice": "Voice Interactions",
    "documents": "Documents Used",
}
KPI_EVENT = {
    "questions": "question_asked",
    "petitions": "petition_generated",
    "voice": "voice_session",
    "documents": "document_used",
}
FEATURE_LABELS = {"qa": "Q&A Assistant", "petition": "Petition Drafting", "search": "Document Search", "voice": "Voice Mode"}

# One aggregated row per (event type, day): (event_type, feature, day, count, seconds)
DayRow = tuple[str, str, date, int, int]


def change_pct(current: float, previous: float) -> int:
    """Percent change against the previous period. No earlier activity: 100 if there is some now, else 0."""
    if previous <= 0:
        return 100 if current > 0 else 0
    return round((current - previous) / previous * 100)


def _downsample(values: list[int], points: int = SPARK_POINTS) -> list[int]:
    if len(values) <= points:
        return values
    size = len(values) / points
    return [sum(values[round(i * size):round((i + 1) * size)]) for i in range(points)]


def format_hours(seconds: int) -> str:
    hours = seconds / 3600
    return f"{hours:.1f} hrs" if 0 < hours < 10 else f"{round(hours)} hrs"


def build_dashboard(rows: Iterable[DayRow], recent: list[dict], today: date, days: int) -> dict:
    """rows cover the current period and the one before it (2 x days)."""
    start = today - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)
    day_list = [start + timedelta(days=i) for i in range(days)]
    count = {t: {d: 0 for d in day_list} for t in KPI_EVENT.values()}
    seconds = {"voice_session": 0}
    prev_count = {t: 0 for t in KPI_EVENT.values()}
    prev_seconds = 0
    feature_count: dict[str, int] = {}
    for event_type, feature, day, n, secs in rows:
        if day >= start:
            if event_type in count and day in count[event_type]:
                count[event_type][day] += n
                feature_count[feature] = feature_count.get(feature, 0) + n
            if event_type == "voice_session":
                seconds["voice_session"] += secs
        elif day >= prev_start and event_type in prev_count:
            prev_count[event_type] += n
            if event_type == "voice_session":
                prev_seconds += secs

    kpis = []
    for key, event_type in KPI_EVENT.items():
        daily = [count[event_type][d] for d in day_list]
        if key == "voice":
            current, previous, value = seconds["voice_session"], prev_seconds, format_hours(seconds["voice_session"])
        else:
            current, previous = sum(daily), prev_count[event_type]
            value = str(current)
        kpis.append({"key": key, "label": KPI_LABELS[key], "value": value,
                     "changePct": change_pct(current, previous), "series": _downsample(daily)})

    total = sum(feature_count.values())
    features = [{"key": key, "label": FEATURE_LABELS.get(key, key), "percent": round(n / total * 100)}
                for key, n in sorted(feature_count.items(), key=lambda item: -item[1])] if total else []
    return {
        "kpis": kpis,
        "timeseries": [{"date": d.isoformat(), "questions": count["question_asked"][d], "documents": count["document_used"][d]}
                       for d in day_list],
        "features": features,
        "recent": recent,
    }


ACTIVITY_TYPE = {"question_asked": "question", "petition_generated": "petition",
                 "document_used": "document", "voice_session": "voice"}


def recent_item(row: dict) -> dict:
    created: datetime = row["created_at"]
    return {"id": str(row["id"]), "type": ACTIVITY_TYPE[row["event_type"]], "text": row["label"] or "Activity",
            "at": created.isoformat()}
