import json

import pytest

from app.kg import health
from app.kg.graphstore import driver as graph_driver
from tests.fake_neo4j import FakeDriver

KG_VARIABLES = ["KG_ENABLED", "KG_GRAPH_ENABLED", "KG_ENV", "NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "NEO4J_DATABASE", "KG_MAX_DEPTH",
                "NEO4J_CONNECT_TIMEOUT", "NEO4J_TX_RETRY_SECONDS"]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in KG_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    graph_driver.reset_for_tests(None)
    yield
    graph_driver.reset_for_tests(None)


def test_default_report_is_everything_off_and_opens_no_connection():
    spy = FakeDriver()
    report = health.kg_health(driver=spy)                 # no probe: the driver must not even be asked
    assert report["enabled"] is False and report["graph_enabled"] is False
    assert report["configured"] is False and report["reachable"] is None and report["error_code"] is None
    assert report["kg_env"] == "dev" and report["database"] == "neo4j" and report["schema_version"] == 1
    assert spy.opened == 0


def test_without_a_probe_nothing_is_imported_or_connected(monkeypatch):
    monkeypatch.setenv("NEO4J_PASSWORD", "a-long-dev-password")
    called = []
    monkeypatch.setattr(graph_driver, "get_driver", lambda: called.append(1))
    report = health.kg_health()
    assert report["configured"] is True and report["reachable"] is None and called == []


def test_probe_without_a_password_reports_not_configured_and_does_not_connect(monkeypatch):
    monkeypatch.setattr(graph_driver, "get_driver", lambda: pytest.fail("must not connect without a password"))
    report = health.kg_health(probe=True)
    assert report["reachable"] is False and report["error_code"] == "GRAPH_NOT_CONFIGURED"


def test_probe_succeeds_against_a_working_driver():
    report = health.kg_health(probe=True, driver=FakeDriver(), clock=iter([1.0, 1.0123]).__next__)
    assert report["reachable"] is True and report["error_code"] is None and report["latency_ms"] == 12.3


@pytest.mark.parametrize("error_name,code", [("ServiceUnavailable", "GRAPH_UNAVAILABLE"), ("AuthError", "GRAPH_AUTH_FAILED"), ("Weird", "GRAPH_ERROR")])
def test_probe_failures_become_short_codes_without_driver_text(error_name, code):
    driver = FakeDriver()
    driver.verify_error = type(error_name, (Exception,), {})("bolt://secret-host:7687 user=neo4j password=hunter2")
    report = health.kg_health(probe=True, driver=driver)
    assert report["reachable"] is False and report["error_code"] == code
    assert "hunter2" not in json.dumps(report) and "secret-host" not in json.dumps(report)


def test_invalid_settings_give_a_code_not_a_crash(monkeypatch):
    monkeypatch.setenv("KG_MAX_DEPTH", "99")
    report = health.kg_health(probe=True, driver=FakeDriver())
    assert report["error_code"] == "KG_SETTINGS_INVALID" and report["enabled"] is False and report["reachable"] is None


def test_the_report_never_contains_the_password_or_uri(monkeypatch):
    monkeypatch.setenv("NEO4J_PASSWORD", "super-secret-value")
    monkeypatch.setenv("NEO4J_URI", "bolt://db.internal:7687")
    text = json.dumps(health.kg_health(probe=True, driver=FakeDriver()))
    assert "super-secret-value" not in text and "db.internal" not in text


def test_flags_are_reported_as_set(monkeypatch):
    monkeypatch.setenv("KG_ENABLED", "1")
    monkeypatch.setenv("KG_GRAPH_ENABLED", "1")
    monkeypatch.setenv("KG_ENV", "scratch")
    report = health.kg_health()
    assert report["enabled"] is True and report["graph_enabled"] is True and report["kg_env"] == "scratch"
