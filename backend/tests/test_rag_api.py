"""POST /api/v1/rag/answers: off by default (404 before login), authentication, request validation, audit log, metrics, and the unchanged petition chat."""
import base64
import logging

import pytest



from app.api import rag_answers  # noqa: E402
from app.api.auth import USERS  # noqa: E402
from app.api.main import app  # noqa: E402
from app.rag.metrics import METRICS  # noqa: E402
from app.search.access import UNRESTRICTED  # noqa: E402
from tests.asgi_client import Client  # noqa: E402
from tests.rag_answer_helpers import GOOD_CLAIM, QUESTION, TWO_SOURCES, FakeLlm, model_json, service, settings  # noqa: E402

PASSWORD = "test-password-not-default"
ADMIN = next((name for name, user in USERS.items() if user["role"] == "admin"), None)


def basic(user: str, password: str = PASSWORD) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


@pytest.fixture
def client():
    return Client(app)


@pytest.fixture
def enabled(monkeypatch):
    """The endpoint switched on, with a fake model and fake retrieval behind it. Claude's final wording step is an external call: it is stubbed to hand the
    verified answer back unchanged, so these tests check the endpoint and the pipeline, not a network call."""
    monkeypatch.setattr(rag_answers, "rewrite", lambda question, answer, model, effort, run_query=None: answer)
    config = settings(endpoint_enabled=True)
    svc = service(TWO_SOURCES, FakeLlm(model_json([GOOD_CLAIM])), config=config, metrics=METRICS)
    app.dependency_overrides[rag_answers.get_settings] = lambda: config
    app.dependency_overrides[rag_answers.get_service] = lambda: svc
    METRICS.reset()
    yield svc
    app.dependency_overrides.clear()


def post(client, body=None, user=None, **kwargs):
    return client.post("/api/v1/rag/answers", json=body if body is not None else {"question": QUESTION}, headers=basic(user or ADMIN), **kwargs)


def test_the_endpoint_is_off_by_default_and_answers_404_even_without_a_login(client):
    app.dependency_overrides[rag_answers.get_settings] = lambda: settings(endpoint_enabled=False)
    try:
        assert client.post("/api/v1/rag/answers", json={"question": QUESTION}).status_code == 404  # not 401: the route does not exist yet
        assert post(client).status_code == 404
        assert client.get("/api/v1/rag/metrics", headers=basic(ADMIN)).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_the_real_default_settings_keep_it_off():
    from app.rag.settings import RagSettings
    assert RagSettings.from_env({}).endpoint_enabled is False


def test_a_login_is_required_when_it_is_on(client, enabled):
    assert client.post("/api/v1/rag/answers", json={"question": QUESTION}).status_code == 401
    assert client.post("/api/v1/rag/answers", json={"question": QUESTION}, headers=basic(ADMIN, "wrong")).status_code == 401


def test_an_answer_comes_back_as_the_documented_json(client, enabled):
    response = post(client)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered" and body["answer"] == "The petition was filed on 12.03.2023. [1]"
    assert body["citations"][0]["marker"] == 1 and body["citations"][0]["source_url"] is None and body["refusal"] is None
    assert body["trace_id"] and body["model"]["prompt_version"] == "v1" and body["grounding"]["claims_kept"] == 1


def test_a_refusal_is_a_normal_200_with_no_answer_text(client, enabled):
    app.dependency_overrides[rag_answers.get_service] = lambda: service((), FakeLlm(model_json()), config=settings(endpoint_enabled=True))
    body = post(client).json()
    assert body["status"] == "insufficient" and body["answer"] is None and body["citations"] == [] and body["refusal"]["reason"]


def test_bad_requests_are_rejected_before_anything_runs(client, enabled):
    assert post(client, {"question": "  "}).status_code == 422
    assert post(client, {"question": "x" * 2001}).status_code == 422
    assert post(client, {"question": QUESTION, "filters": {"language": "klingon"}}).status_code == 422
    assert post(client, {"question": QUESTION, "unknown": 1}).status_code == 422
    assert enabled.runner is not None and not enabled.metrics.snapshot()["requests"]


def test_as_of_is_refused_rather_than_silently_ignored(client, enabled):
    response = post(client, {"question": QUESTION, "options": {"as_of": "2024-01-01"}})
    assert response.status_code == 422 and "as_of" in response.json()["detail"]


def test_history_and_conversation_id_are_accepted(client, enabled):
    body = {"question": QUESTION, "conversation_id": "c-1", "history": [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}]}
    assert post(client, body).status_code == 200


def test_the_audit_log_names_user_status_and_filters_but_never_the_question_or_answer(client, enabled, caplog):
    with caplog.at_level(logging.INFO, logger="rag.audit"):
        response = post(client, {"question": "When did Rajan file the confidential writ petition?", "conversation_id": "c-9", "filters": {"court": "Madras", "language": "tamil"}})
    line = next(r.getMessage() for r in caplog.records if r.name == "rag.audit")
    assert response.status_code == 200 and f"trace={response.json()['trace_id']}" in line and f"user={ADMIN}" in line and "role=admin" in line
    assert "filters=['court', 'language']" in line and "status=answered" in line and "citations=1" in line and "conversation=c-9" in line
    for secret in ("Rajan", "confidential", "12.03.2023", "Madras"):
        assert secret not in line


def test_metrics_are_for_admins_only_and_hold_counts_not_text(client, enabled):
    post(client)
    snap = client.get("/api/v1/rag/metrics", headers=basic(ADMIN)).json()
    assert snap["requests"] == 1 and snap["by_status"] == {"answered": 1} and "Rajan" not in str(snap)
    viewer = next((n for n, u in USERS.items() if u["role"] != "admin"), None)
    if viewer:
        assert client.get("/api/v1/rag/metrics", headers=basic(viewer)).status_code == 403


def test_the_petition_chat_routes_are_not_touched():
    paths = {route.path for route in app.routes}
    assert any(p.startswith("/api/chats") or "chat" in p for p in paths) and "/api/v1/rag/answers" in paths


def test_the_model_list_needs_a_login_and_offers_claude_models_only_when_claude_answers(client, enabled):
    assert client.get("/api/v1/rag/models").status_code == 401
    local = client.get("/api/v1/rag/models", headers=basic(ADMIN)).json()
    assert local["provider"] == "claude"
    app.dependency_overrides[rag_answers.get_settings] = lambda: settings(endpoint_enabled=True, llm_provider="claude")
    claude = client.get("/api/v1/rag/models", headers=basic(ADMIN)).json()
    assert claude["default"] == "opus" and [m["id"] for m in claude["models"]] == ["opus", "sonnet", "haiku"]


def test_a_picked_model_gets_its_own_service_and_an_unknown_one_is_rejected(client, enabled, monkeypatch):
    config = settings(endpoint_enabled=True, llm_provider="claude")
    monkeypatch.setattr(rag_answers, "get_settings", lambda: config)
    monkeypatch.setattr(rag_answers, "_services", {})
    default = object()
    assert rag_answers.service_for(None, default) is default and rag_answers.service_for("opus", default) is default
    haiku = rag_answers.service_for("haiku", default)
    assert haiku is not default and haiku.settings.claude_model == "claude-haiku-5-5" and rag_answers.service_for("haiku", default) is haiku
    assert post(client, {"question": QUESTION, "options": {"model": "gpt-9"}}).status_code == 422
    assert post(client, {"question": QUESTION, "options": {"model": "opus"}}).status_code == 200


# ---- conversation context in the document answer path (Phase 1) -----------------------------------------------------------------------------
PRIOR = [{"role": "user", "content": "Who opposed the refund petition?"}, {"role": "assistant", "content": "The first accused, Rajan, opposed it."}]
STANDALONE = "Who opposed the refund petition, the second accused?"


@pytest.fixture
def spy(monkeypatch, enabled):
    """Records what the pipeline received and what Answer History saved; the saved conversation is faked (its SQL has its own tests)."""
    seen = {"questions": [], "histories": [], "saved": [], "context_calls": [], "rewrites": []}
    real = enabled.answer

    def answer(request, scope, **kwargs):
        seen["questions"].append(request.question)
        seen["histories"].append([turn.content for turn in request.history])
        return real(request, scope, **kwargs)
    monkeypatch.setattr(enabled, "answer", answer)
    monkeypatch.setattr(rag_answers.answer_history, "record_turn", lambda user, cid, kind, question, *rest: seen["saved"].append((cid, kind, question)) or True)
    monkeypatch.setattr(rag_answers.answer_history, "recent_context", lambda *args: seen["context_calls"].append(args) or PRIOR)
    monkeypatch.setattr(rag_answers, "standalone_question", lambda question, context, model: seen["rewrites"].append((question, context)) or STANDALONE)
    monkeypatch.delenv("CHAT_CONVERSATION_CONTEXT", raising=False)
    return seen


def test_a_follow_up_is_answered_as_a_standalone_question_but_saved_as_typed(client, spy):
    body = {"question": "and the second accused?", "conversation_id": "12", "history": [{"role": "user", "content": "sent by the browser"}]}
    assert post(client, body).status_code == 200
    assert spy["questions"] == [STANDALONE] and spy["histories"] == [[]]  # the pipeline (and so the cache key) sees the standalone question alone
    assert spy["saved"] == [("12", "ask", "and the second accused?")]  # Answer History keeps what the user typed
    username, conversation_id, access, turns = spy["context_calls"][0]
    assert username == ADMIN and conversation_id == "12" and turns == 6  # the caller's own saved chat, RagSettings.history_max_turns
    assert spy["rewrites"] == [("and the second accused?", PRIOR)]  # earlier turns come from the server, never from the request


def test_the_first_question_flow_is_unchanged(client, spy):
    body = {"question": "and the second accused?", "history": [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "hi"}]}
    assert post(client, body).status_code == 200  # no conversation_id: nothing is read, nothing is rewritten
    assert spy["questions"] == ["and the second accused?"] and spy["histories"] == [["hello", "hi"]]
    assert spy["context_calls"] == [] and spy["rewrites"] == [] and spy["saved"] == [(None, "ask", "and the second accused?")]


def test_a_specific_question_is_never_rewritten(client, spy):
    assert post(client, {"question": "When was the encroachment notice sent to the respondent?", "conversation_id": "12"}).status_code == 200
    assert spy["questions"] == ["When was the encroachment notice sent to the respondent?"] and spy["context_calls"] == [] and spy["rewrites"] == []


def test_with_the_flag_off_the_old_behaviour_is_kept(client, spy, monkeypatch):
    monkeypatch.setenv("CHAT_CONVERSATION_CONTEXT", "false")
    body = {"question": "and the second accused?", "conversation_id": "12", "history": [{"role": "user", "content": "hello"}]}
    assert post(client, body).status_code == 200
    assert spy["questions"] == ["and the second accused?"] and spy["histories"] == [["hello"]] and spy["context_calls"] == [] and spy["rewrites"] == []


def test_a_failed_rewrite_or_an_empty_conversation_leaves_the_request_as_it_was(client, spy, monkeypatch):
    monkeypatch.setattr(rag_answers, "standalone_question", lambda question, context, model: question)  # what a failed rewrite returns
    body = {"question": "and the second accused?", "conversation_id": "12", "history": [{"role": "user", "content": "hello"}]}
    assert post(client, body).status_code == 200 and spy["questions"] == ["and the second accused?"] and spy["histories"] == [["hello"]]
    from app.services.general_chat import standalone_question as real  # the real one, with no saved turns: no Claude call at all
    monkeypatch.setattr(rag_answers, "standalone_question", real)
    monkeypatch.setattr(rag_answers.answer_history, "recent_context", lambda *args: [])
    monkeypatch.setattr("app.services.general_chat.sdk_query", lambda *args, **kwargs: pytest.fail("Claude must not be called without context"))
    request = rag_answers.RagRequest(question="and the second accused?", conversation_id="12")
    scope = rag_answers.UserScope(username=ADMIN, role="admin", access=UNRESTRICTED)
    assert rag_answers.standalone_request(request, {"username": ADMIN}, scope, settings()) is request
