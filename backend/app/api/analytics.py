"""Usage dashboard data. Every signed-in user sees only their own usage."""
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import current_user
from app.db import usage_repo
from app.services import usage_analytics

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
MAX_CUSTOM_DAYS = 366


def resolve_period(range_key: str, date_from: Optional[date], date_to: Optional[date], today: date) -> tuple[date, int]:
    """(last day, number of days). A custom from/to pair wins over the preset range."""
    if date_from is None and date_to is None:
        return today, usage_analytics.RANGE_DAYS[range_key]
    if date_from is None or date_to is None:
        raise HTTPException(status_code=422, detail="Give both a start and an end date")
    if date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date must not be after the end date")
    if date_to > today:
        raise HTTPException(status_code=422, detail="The end date cannot be in the future")
    days = (date_to - date_from).days + 1
    if days > MAX_CUSTOM_DAYS:
        raise HTTPException(status_code=422, detail=f"Pick at most {MAX_CUSTOM_DAYS} days")
    return date_to, days


@router.get("/dashboard")
def dashboard(
    range: Literal["7d", "30d", "90d"] = Query("30d"),
    date_from: Optional[date] = Query(None, alias="from"),
    date_to: Optional[date] = Query(None, alias="to"),
    feature: Optional[Literal["qa", "petition", "search", "voice"]] = Query(None),
    user: dict = Depends(current_user),
) -> dict:
    today = datetime.now(timezone.utc).date()
    end, days = resolve_period(range, date_from, date_to, today)
    since = end - timedelta(days=2 * days - 1)
    rows = usage_repo.daily_counts(user["username"], since, end, feature)
    recent = [usage_analytics.recent_item(row) for row in usage_repo.recent_events(user["username"], feature=feature)]
    return usage_analytics.build_dashboard(rows, recent, end, days)
