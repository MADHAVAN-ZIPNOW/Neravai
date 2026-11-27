"""Usage dashboard numbers and the endpoint, with no database."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.api import analytics
from app.services import usage_analytics as ua

TODAY = date(2026, 11, 27)
ALICE = {"username": "alice", "role": "viewer"}


def day(offset: int) -> date:
    return TODAY - timedelta(days=offset)


def test_change_pct_cases():
    assert ua.change_pct(112, 100) == 12
    assert ua.change_pct(50, 100) == -50
    assert ua.change_pct(5, 0) == 100
    assert ua.change_pct(0, 0) == 0


def test_kpis_use_current_period_and_compare_with_previous():
    rows = [
        ("question_asked", "qa", day(0), 6, 0),
        ("question_asked", "qa", day(3), 4, 0),      # current: 10
        ("question_asked", "qa", day(10), 5, 0),     # previous 7-day period: 5
        ("question_asked", "qa", day(20), 99, 0),    # older than two periods: ignored
    ]
    data = ua.build_dashboard(rows, [], TODAY, 7)
    questions = data["kpis"][0]
    assert (questions["key"], questions["value"], questions["changePct"]) == ("questions", "10", 100)
    assert len(data["timeseries"]) == 7 and data["timeseries"][-1] == {"date": "2026-11-27", "questions": 6, "documents": 0}


def test_voice_is_shown_in_hours():
    rows = [("voice_session", "voice", day(1), 2, 7200)]
    voice = ua.build_dashboard(rows, [], TODAY, 7)["kpis"][2]
    assert voice["value"] == "2.0 hrs" and ua.format_hours(12 * 3600) == "12 hrs"


def test_feature_shares_and_empty_state():
    rows = [("question_asked", "qa", day(0), 3, 0), ("petition_generated", "petition", day(0), 1, 0)]
    shares = ua.build_dashboard(rows, [], TODAY, 30)["features"]
    assert [(s["key"], s["percent"]) for s in shares] == [("qa", 75), ("petition", 25)]
    empty = ua.build_dashboard([], [], TODAY, 30)
    assert empty["features"] == [] and all(k["value"] in ("0", "0 hrs") for k in empty["kpis"])


def test_sparkline_has_at_most_twelve_points():
    data = ua.build_dashboard([], [], TODAY, 90)
    assert all(len(k["series"]) == ua.SPARK_POINTS for k in data["kpis"])
    assert len(ua.build_dashboard([], [], TODAY, 7)["kpis"][0]["series"]) == 7


def test_endpoint_asks_only_for_the_signed_in_users_events(monkeypatch):
    seen = {}
    monkeypatch.setattr(analytics.usage_repo, "daily_counts", lambda username, since, until=None, feature=None: seen.update(user=username, since=since) or [])
    created = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(analytics.usage_repo, "recent_events", lambda username, limit=10, feature=None: [
        {"id": 7, "event_type": "question_asked", "label": "Asked a question", "created_at": created}])
    body = analytics.dashboard(range="7d", date_from=None, date_to=None, feature=None, user=ALICE)
    assert seen["user"] == "alice"
    assert body["recent"] == [{"id": "7", "type": "question", "text": "Asked a question", "at": created.isoformat()}]
    assert [k["key"] for k in body["kpis"]] == ["questions", "petitions", "voice", "documents"]


def test_bad_range_is_rejected_by_the_route():
    from fastapi.testclient import TestClient
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(analytics.router)
    app.dependency_overrides[analytics.current_user] = lambda: ALICE
    response = TestClient(app).get("/api/analytics/dashboard?range=1y")
    assert response.status_code == 422


# ---- QA edge cases (#1958) ----

def test_window_boundaries_are_exact():
    """Today and the first day of the period count as current; the day before it is the previous period."""
    rows = [("question_asked", "qa", day(6), 1, 0), ("question_asked", "qa", day(7), 10, 0)]
    q = ua.build_dashboard(rows, [], TODAY, 7)["kpis"][0]
    assert q["value"] == "1" and q["changePct"] == -90


def test_future_and_ancient_events_are_ignored():
    rows = [("question_asked", "qa", TODAY + timedelta(days=1), 50, 0), ("question_asked", "qa", day(400), 50, 0)]
    data = ua.build_dashboard(rows, [], TODAY, 30)
    assert data["kpis"][0]["value"] == "0" and data["features"] == []
    assert all(p["questions"] == 0 for p in data["timeseries"])


def test_decrease_is_negative_and_no_change_is_zero():
    assert ua.change_pct(80, 100) == -20
    assert ua.change_pct(100, 100) == 0
    assert ua.change_pct(0, 10) == -100


def test_90_day_range_has_90_points_and_sparkline_keeps_the_total():
    rows = [("question_asked", "qa", day(i), 1, 0) for i in range(90)]
    data = ua.build_dashboard(rows, [], TODAY, 90)
    assert len(data["timeseries"]) == 90 and data["kpis"][0]["value"] == "90"
    assert sum(data["kpis"][0]["series"]) == 90 and len(data["kpis"][0]["series"]) == ua.SPARK_POINTS


def test_same_day_rows_for_different_types_do_not_mix():
    rows = [("question_asked", "qa", day(0), 2, 0), ("document_used", "search", day(0), 7, 0)]
    point = ua.build_dashboard(rows, [], TODAY, 7)["timeseries"][-1]
    assert (point["questions"], point["documents"]) == (2, 7)


def test_voice_with_no_duration_shows_zero_hours_and_short_calls_show_a_decimal():
    assert ua.format_hours(0) == "0 hrs"
    assert ua.format_hours(1800) == "0.5 hrs"
    assert ua.format_hours(36000) == "10 hrs"


def test_voice_change_compares_seconds_not_session_counts():
    rows = [("voice_session", "voice", day(1), 1, 3600), ("voice_session", "voice", day(9), 5, 1800)]
    voice = ua.build_dashboard(rows, [], TODAY, 7)["kpis"][2]
    assert voice["value"] == "1.0 hrs" and voice["changePct"] == 100


def test_unknown_feature_still_gets_a_label_and_percentages_add_up_closely():
    rows = [("question_asked", "mystery", day(0), 1, 0), ("question_asked", "qa", day(0), 2, 0)]
    shares = ua.build_dashboard(rows, [], TODAY, 7)["features"]
    assert shares[0]["key"] == "qa" and {s["key"] for s in shares} == {"qa", "mystery"}
    assert 99 <= sum(s["percent"] for s in shares) <= 101


def test_recent_item_without_label_gets_a_safe_default():
    created = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)
    item = ua.recent_item({"id": 1, "event_type": "voice_session", "label": None, "created_at": created})
    assert item["text"] == "Activity" and item["type"] == "voice"


def test_stored_labels_never_carry_question_text():
    from app.db import usage_repo
    assert all(len(label) < 40 for label in usage_repo.LABELS.values())


@pytest.mark.parametrize("value", ["", "0d", "7", "30D", "all"])
def test_malformed_ranges_are_rejected(value):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(analytics.router)
    app.dependency_overrides[analytics.current_user] = lambda: ALICE
    assert TestClient(app).get(f"/api/analytics/dashboard?range={value}").status_code == 422


def test_endpoint_requires_sign_in():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(analytics.router)
    assert TestClient(app).get("/api/analytics/dashboard").status_code == 401


def test_endpoint_survives_a_database_error_with_a_clean_500(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    def broken(username, since, until=None, feature=None):
        raise RuntimeError("database is down")

    monkeypatch.setattr(analytics.usage_repo, "daily_counts", broken)
    app = FastAPI()
    app.include_router(analytics.router)
    app.dependency_overrides[analytics.current_user] = lambda: ALICE
    response = TestClient(app, raise_server_exceptions=False).get("/api/analytics/dashboard")
    assert response.status_code == 500 and "database" not in response.text.lower()


# ---- custom date range and module filter (#1956) ----

def client_with(monkeypatch, rows=None, calls=None):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    def fake_counts(username, since, until=None, feature=None):
        if calls is not None:
            calls.append((username, since, until, feature))
        return rows or []

    monkeypatch.setattr(analytics.usage_repo, "daily_counts", fake_counts)
    monkeypatch.setattr(analytics.usage_repo, "recent_events", lambda username, limit=10, feature=None: [])
    app = FastAPI()
    app.include_router(analytics.router)
    app.dependency_overrides[analytics.current_user] = lambda: ALICE
    return TestClient(app)


def test_custom_range_sets_the_period_and_the_previous_period(monkeypatch):
    calls = []
    today = datetime.now(timezone.utc).date()
    start, end = today - timedelta(days=9), today - timedelta(days=5)  # 5 days
    body = client_with(monkeypatch, calls=calls).get(f"/api/analytics/dashboard?from={start}&to={end}").json()
    assert len(body["timeseries"]) == 5 and body["timeseries"][-1]["date"] == end.isoformat()
    assert calls[0][1:3] == (start - timedelta(days=5), end)


def test_custom_range_validation(monkeypatch):
    client = client_with(monkeypatch)
    today = datetime.now(timezone.utc).date()
    ok, tomorrow = today.isoformat(), (today + timedelta(days=1)).isoformat()
    assert client.get(f"/api/analytics/dashboard?from={ok}").status_code == 422          # only one date
    assert client.get(f"/api/analytics/dashboard?from={ok}&to={(today - timedelta(days=1)).isoformat()}").status_code == 422
    assert client.get(f"/api/analytics/dashboard?from={ok}&to={tomorrow}").status_code == 422  # future
    assert client.get(f"/api/analytics/dashboard?from=2020-01-01&to={ok}").status_code == 422  # too long
    assert client.get("/api/analytics/dashboard?from=not-a-date&to=also-not").status_code == 422
    assert client.get(f"/api/analytics/dashboard?from={ok}&to={ok}").status_code == 200  # one day is fine


def test_feature_filter_is_passed_to_the_query_and_validated(monkeypatch):
    calls = []
    client = client_with(monkeypatch, calls=calls)
    assert client.get("/api/analytics/dashboard?feature=voice").status_code == 200
    assert calls[0][3] == "voice"
    assert client.get("/api/analytics/dashboard").status_code == 200 and calls[1][3] is None
    assert client.get("/api/analytics/dashboard?feature=hacking").status_code == 422
