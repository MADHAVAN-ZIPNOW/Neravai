"""Access scope (who may see which chunks) and the request shape of POST /api/search/results/fuse."""
import json

import pytest
from pydantic import ValidationError

from app.api.search_fusion import to_variations
from dataclasses import replace

from app.search.access import DENY_ALL, UNRESTRICTED, AccessScope, access_sql, scope_for_user as signed_in_scope


def scope_for_user(user):
    """The policy part of the scope: the private-upload owner (added for every signed-in user) is tested in test_chat_upload_rules."""
    return replace(signed_in_scope(user), private_owner=None)

from app.search.filters import SearchFilters, build_filter_sql
from app.search.fuse_schemas import FuseRequest

VIEWER = {"username": "asha", "role": "viewer"}
RULES = {"default": "allow",
         "roles": {"viewer": {"folders": ["Clients\\Raja/"]}},
         "users": {"asha": {"folders": ["clients/kumar"], "case_numbers": ["W.P. No. 5 of 2024"], "document_ids": [9]}}}


def rules(monkeypatch, value):
    monkeypatch.setenv("SEARCH_ACCESS_RULES_JSON", value if isinstance(value, str) else json.dumps(value))


# ---- who gets which scope ----

def test_admin_is_never_restricted_and_no_rules_means_what_the_api_does_today(monkeypatch):
    rules(monkeypatch, {"default": "deny"})
    assert scope_for_user({"username": "root", "role": "admin"}) == UNRESTRICTED
    monkeypatch.delenv("SEARCH_ACCESS_RULES_JSON")
    assert scope_for_user(VIEWER) == UNRESTRICTED


def test_a_users_own_rule_wins_over_their_role_rule(monkeypatch):
    rules(monkeypatch, RULES)
    own = scope_for_user(VIEWER)
    assert own == AccessScope(folders=("clients/kumar",), case_numbers=("WP 5/2024",), document_ids=(9,))
    by_role = scope_for_user({"username": "bala", "role": "viewer"})
    assert by_role == AccessScope(folders=("clients/raja",))  # separators and case are tidied


def test_a_user_with_no_rule_gets_the_default(monkeypatch):
    rules(monkeypatch, {"default": "deny", "roles": {"viewer": {"folders": ["a"]}}})
    assert scope_for_user({"username": "x", "role": "uploader"}).denies_everything
    rules(monkeypatch, {"default": "allow", "roles": {"viewer": {"folders": ["a"]}}})
    assert scope_for_user({"username": "x", "role": "uploader"}) == UNRESTRICTED


@pytest.mark.parametrize("broken", ["{not json", '{"users": []}', '{"users": {"asha": {"document_ids": ["x"]}}}', "[1, 2]"])
def test_a_policy_that_cannot_be_read_denies_everything(monkeypatch, broken):
    rules(monkeypatch, broken)
    assert scope_for_user(VIEWER).denies_everything


def test_a_rule_with_no_entries_shows_nothing(monkeypatch):
    rules(monkeypatch, {"users": {"asha": {}}})
    assert scope_for_user(VIEWER).denies_everything


# ---- what a scope allows ----

def test_a_scope_allows_by_folder_case_number_or_document_id():
    scope = AccessScope(folders=("clients/raja",), case_numbers=("WP 5/2024",), document_ids=(9,))
    assert scope.allows(1, {"folder_path": "clients/raja"})
    assert scope.allows(1, {"folder_path": "Clients\\Raja\\case 1"})
    assert not scope.allows(1, {"folder_path": "clients/rajan"})  # a folder name that merely starts the same
    assert not scope.allows(1, {"folder_path": "clients"}) and not scope.allows(1, {})
    assert scope.allows(2, {"folder_path": "elsewhere", "case_numbers": ["WP 5/2024", "WP 6/2024"]})
    assert scope.allows(9, None) and not scope.allows(10, None)
    assert UNRESTRICTED.allows(1, None) and not DENY_ALL.allows(1, {"folder_path": "x"})


def test_access_becomes_sql_that_is_always_parameterised():
    assert access_sql(None) == ("", {}) and access_sql(UNRESTRICTED) == ("", {})
    assert access_sql(DENY_ALL) == (" AND FALSE", {})
    sql, params = access_sql(AccessScope(folders=("clients/a_b", "x"), case_numbers=("WP 5/2024",), document_ids=(3, 4)), "c2")
    assert sql.startswith(" AND (") and "c2.metadata" in sql and " c." not in sql
    assert params["a_folder_like_0"] == "clients/a\\_b/%" and params["a_documents"] == [3, 4]
    assert json.loads(params["a_case_0"]) == {"case_numbers": ["WP 5/2024"]} and "clients" not in sql


def test_the_access_condition_travels_with_the_metadata_filters():
    sql, params = build_filter_sql(SearchFilters(court="madras", access=AccessScope(folders=("a",))))
    assert "f_court" in params and "a_folder_0" in params and sql.count(" AND ") >= 2
    assert build_filter_sql(SearchFilters(access=DENY_ALL))[0] == " AND FALSE"
    assert build_filter_sql(SearchFilters(access=UNRESTRICTED)) == ("", {})


# ---- request shape ----

def item(**changes):
    return {"search_method": "dense", "chunk_id": "12", "rank": 1, "raw_score": 0.9, **changes}


def request(*items, **extra):
    return FuseRequest(query_variations=[{"query_id": "q1", "results": list(items)}], **extra)


def test_the_documented_request_is_accepted_and_methods_are_tidied():
    parsed = request(item(), item(search_method="sparse", chunk_id=3, rank=2), item(search_method="Multi-Vector", rank=3),
                     item(search_method="metadata_filtered_bm25", rank=4), top_k=5,
                     filters={"court": "Madras", "folder": "clients"}, enable_near_duplicate_suppression=False)
    assert [r.search_method for r in parsed.query_variations[0].results] == ["dense", "bm25", "multivector", "metadata_bm25"]
    assert parsed.top_k == 5 and parsed.enable_near_duplicate_suppression is False


def test_defaults_and_empty_requests():
    parsed = FuseRequest()
    assert parsed.query_variations == [] and parsed.top_k == 20 and parsed.enable_near_duplicate_suppression is None
    assert to_variations(parsed) == []
    assert request().query_variations[0].results == []


@pytest.mark.parametrize("bad", [
    dict(query_variations=[{"query_id": "q", "results": [item(search_method="hybrid")]}]),
    dict(query_variations=[{"query_id": "q", "results": [item(search_method="telepathy")]}]),
    dict(query_variations=[{"query_id": "q", "results": [item(rank=0)]}]),
    dict(query_variations=[{"query_id": "", "results": []}]),
    dict(query_variations=[{"query_id": "q", "results": []}, {"query_id": "q", "results": []}]),
    dict(query_variations=[{"query_id": f"q{i}", "results": []} for i in range(11)]),
    dict(top_k=0), dict(top_k=101),
])
def test_bad_requests_are_refused(bad):
    with pytest.raises(ValidationError):
        FuseRequest(**bad)


def test_hybrid_lists_are_refused_with_a_hint_because_they_are_already_fused():
    with pytest.raises(ValidationError, match="already fused"):
        request(item(search_method="hybrid"))


def test_the_request_becomes_raw_results_with_ids_left_as_received():
    parsed = request(item(chunk_id="007"), item(chunk_id=None, vector_id=55, rank=2))
    raws = to_variations(parsed)[0].results
    assert [(r.chunk_id, r.vector_id, r.query_id, r.search_method) for r in raws] == [("007", None, "q1", "dense"), (None, 55, "q1", "dense")]
    assert raws[0].retrieved_at.tzinfo is not None
