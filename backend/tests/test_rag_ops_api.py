"""A6 through the HTTP API: one trace per request (request, auth, answer, response spans) with the answer's trace id, and the admin-only
cache, trace and Prometheus endpoints. Everything returned is ids, counts, codes and timings."""
import json

import pytest

from app.api import rag_answers
from app.api.auth import USERS
from app.api.main import app
from app.rag.metrics import METRICS
from tests.a6_helpers import SECRET_QUESTION, SECRETS, CaptureExporter, FakeDb, build, cache_config
from tests.asgi_client import Client
from tests.test_rag_api import ADMIN, basic

VIEWER = next((name for name, user in USERS.items() if user["role"] != "admin"), None)


@pytest.fixture
def client():
    return Client(app)


@pytest.fixture
def live(monkeypatch):
    """The endpoint on, both caches on, a capturing trace exporter, the shared METRICS (as in production). Claude's final wording step is an external call: it is
    stubbed to hand the verified answer back unchanged (the real one is covered in test_cache_final_wording.py)."""
    monkeypatch.setattr(rag_answers, "rewrite", lambda question, answer, model, effort, run_query=None: answer)
    config = cache_config(endpoint_enabled=True)
    exporter = CaptureExporter()
    svc = build(FakeDb(), config=config, metrics=METRICS, exporter=exporter)
    svc.tracer.exporters.append(svc.traces)
    app.dependency_overrides[rag_answers.get_settings] = lambda: config
    app.dependency_overrides[rag_answers.get_service] = lambda: svc
    METRICS.reset()
    yield svc, exporter
    app.dependency_overrides.clear()


def ask(client, user=None):
    return client.post("/api/v1/rag/answers", json={"question": SECRET_QUESTION}, headers=basic(user or ADMIN))


def test_one_trace_per_http_request_with_auth_answer_and_response_spans(client, live):
    svc, exporter = live
    body = ask(client).json()
    trace, = exporter.traces
    names = trace.names()
    assert trace.root().name == "rag.request" and trace.trace_id == body["trace_id"]
    assert {"rag.auth", "rag.answer", "rag.api.response", "rag.stage.generate", "rag.cache.lookup"} <= set(names)
    root = trace.root().attributes
    assert root["http.route"] == "/api/v1/rag/answers" and root["http.response.status_code"] == 200 and root["rag.answer.status"] == "answered"
    auth = next(s for s in trace.spans if s.name == "rag.auth").attributes
    assert auth["enduser.id"] == ADMIN and auth["enduser.role"] == "admin" and trace.rejected == 0


def test_the_trace_endpoints_are_admin_only_and_show_codes_and_timings_only(client, live):
    svc, _ = live
    trace_id = ask(client).json()["trace_id"]
    ask(client)
    recent = client.get("/api/v1/rag/traces", headers=basic(ADMIN)).json()["traces"]
    assert recent[1]["trace_id"] == trace_id and recent[0]["cache"] == "hit" and recent[1]["slowest_stage"].startswith("rag.stage.")
    one = client.get(f"/api/v1/rag/traces/{trace_id}", headers=basic(ADMIN)).json()
    assert one["trace_id"] == trace_id and one["rejected_attributes"] == 0
    assert not any(secret in json.dumps(one) + json.dumps(recent) for secret in SECRETS)
    assert client.get("/api/v1/rag/traces/unknown", headers=basic(ADMIN)).status_code == 404
    assert client.get("/api/v1/rag/traces").status_code == 401
    if VIEWER:
        assert client.get("/api/v1/rag/traces", headers=basic(VIEWER)).status_code == 403
        assert client.get(f"/api/v1/rag/traces/{trace_id}", headers=basic(VIEWER)).status_code == 403


def test_prometheus_metrics_are_admin_only_and_hold_no_text(client, live):
    ask(client)
    response = client.get("/api/v1/rag/metrics/prometheus", headers=basic(ADMIN))
    assert response.status_code == 200 and "rag_requests_total" in response.content.decode()
    assert not any(secret in response.content.decode() for secret in SECRETS)
    assert client.get("/api/v1/rag/metrics/prometheus").status_code == 401
    assert client.get("/api/v1/rag/metrics").status_code == 401
    snapshot = client.get("/api/v1/rag/metrics", headers=basic(ADMIN)).json()
    assert snapshot["requests"] == 1 and "rag_requests_total" in snapshot["metrics"]
    if VIEWER:
        assert client.get("/api/v1/rag/metrics/prometheus", headers=basic(VIEWER)).status_code == 403


def test_cache_state_and_invalidation_are_admin_only_and_safe(client, live):
    ask(client)
    state = client.get("/api/v1/rag/cache", headers=basic(ADMIN)).json()
    assert state["enabled"] and state["caches"]["answer"]["entries"] == 1 and state["caches"]["query"]["entries"] == 1
    assert not any(secret in json.dumps(state) for secret in SECRETS)
    done = client.post("/api/v1/rag/cache/invalidate", json={"cache": "answer", "document_ids": [1]}, headers=basic(ADMIN)).json()
    assert done == {"enabled": True, "invalidated": {"answer": 1}}
    assert client.post("/api/v1/rag/cache/invalidate", json={"cache": "nonsense"}, headers=basic(ADMIN)).status_code == 422
    assert client.post("/api/v1/rag/cache/invalidate", json={}).status_code == 401
    if VIEWER:
        assert client.post("/api/v1/rag/cache/invalidate", json={}, headers=basic(VIEWER)).status_code == 403
        assert client.get("/api/v1/rag/cache", headers=basic(VIEWER)).status_code == 403


def test_the_operations_endpoints_do_not_exist_while_the_answer_endpoint_is_off(client):
    for path in ("/api/v1/rag/cache", "/api/v1/rag/traces", "/api/v1/rag/metrics/prometheus"):
        assert client.get(path).status_code == 404
    assert client.post("/api/v1/rag/cache/invalidate", json={}).status_code == 404
