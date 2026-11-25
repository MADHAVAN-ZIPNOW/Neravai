import pytest

from app.kg.access import KgAccess, KgAccessError, access_cypher, filter_allowed
from app.search.access import DENY_ALL, UNRESTRICTED, AccessScope

CHUNK_META = {"folder_path": "Clients/Raja", "case_numbers": ["w.p. no. 12 of 2024"]}


def access(**overrides):
    values = dict(document_id=7, folder_path="clients/raja", case_numbers=["WP 12/2024"])
    values.update(overrides)
    return KgAccess.build(**values)


def test_from_chunk_normalises_like_the_search_layer():
    built = KgAccess.from_chunk(7, CHUNK_META)
    assert built.document_id == 7 and built.folder_path == "clients/raja" and built.case_numbers == ("WP 12/2024",)
    assert built.access_scope == "folder:clients/raja"
    assert built.workspace_id is None and built.tenant_id is None


def test_scope_label_is_the_narrowest_nameable_thing():
    assert KgAccess.from_chunk(7, {"case_numbers": ["WP 12/2024"]}).access_scope == "case:WP 12/2024"
    assert KgAccess.build(7, "A/B", []).access_scope == "folder:a/b"


@pytest.mark.parametrize("metadata", [None, {}, [], "folder", 5, {"folder_path": "", "case_numbers": []}, {"folder_path": "  "}, {"other": "x"}])
def test_missing_metadata_is_refused(metadata):
    with pytest.raises(KgAccessError) as error:
        KgAccess.from_chunk(7, metadata)
    assert error.value.code == "ACCESS_METADATA_MISSING"


@pytest.mark.parametrize("document_id", [None, 0, -1, "7", 1.5, True])
def test_invalid_document_id_is_refused(document_id):
    with pytest.raises(KgAccessError) as error:
        KgAccess.from_chunk(document_id, CHUNK_META)
    assert error.value.code == "ACCESS_DOCUMENT_ID_INVALID"


@pytest.mark.parametrize("metadata,code", [
    ({"folder_path": 5}, "ACCESS_FOLDER_INVALID"),
    ({"folder_path": "a", "case_numbers": "WP 1/2024"}, "ACCESS_CASE_NUMBERS_INVALID"),
    ({"folder_path": "a", "case_numbers": [1, 2]}, "ACCESS_CASE_NUMBERS_INVALID"),
])
def test_malformed_metadata_is_refused(metadata, code):
    with pytest.raises(KgAccessError) as error:
        KgAccess.from_chunk(7, metadata)
    assert error.value.code == code


def test_errors_carry_codes_not_document_text():
    with pytest.raises(KgAccessError) as error:
        KgAccess.from_chunk(7, {"folder_path": ["SECRET CLIENT NAME"]})
    assert "SECRET" not in str(error.value)


@pytest.mark.parametrize("scope,expected", [
    (UNRESTRICTED, True),
    (DENY_ALL, False),
    (None, False),                                              # a missing scope is a denial here, never "no restriction"
    (AccessScope(folders=("clients/raja",)), True),
    (AccessScope(folders=("clients",)), True),
    (AccessScope(folders=("clients/kumar",)), False),
    (AccessScope(folders=("clients/raj",)), False),             # a prefix of the name is not a parent folder
    (AccessScope(case_numbers=("WP 12/2024",)), True),
    (AccessScope(case_numbers=("WP 99/2024",)), False),
    (AccessScope(document_ids=(7,)), True),
    (AccessScope(document_ids=(8,)), False),
])
def test_decisions_are_exactly_the_existing_access_scope(scope, expected):
    item = access()
    assert item.allows(scope) is expected
    if scope is not None:
        assert item.allows(scope) is scope.allows(item.document_id, item.metadata())


def test_workspace_and_tenant_never_change_a_decision():
    plain = access()
    tagged = access(workspace_id="ws-1", tenant_id="tenant-9")
    for scope in (UNRESTRICTED, DENY_ALL, AccessScope(folders=("clients/raja",)), AccessScope(folders=("other",))):
        assert plain.allows(scope) == tagged.allows(scope)
    assert tagged.workspace_id == "ws-1" and tagged.tenant_id == "tenant-9"


@pytest.mark.parametrize("value", ["", "  ", 5, "x" * 65])
def test_workspace_and_tenant_ids_are_validated_when_given(value):
    with pytest.raises(KgAccessError):
        access(workspace_id=value)
    with pytest.raises(KgAccessError):
        access(tenant_id=value)


def test_properties_written_on_every_node_and_relationship():
    props = access().to_properties("dev")
    assert props == {"document_id": 7, "folder_path": "clients/raja", "case_numbers": ["WP 12/2024"], "access_scope": "folder:clients/raja", "kg_env": "dev"}
    with_ids = access(workspace_id="ws", tenant_id="t").to_properties("dev")
    assert with_ids["workspace_id"] == "ws" and with_ids["tenant_id"] == "t"


def test_properties_round_trip_and_unreadable_properties_are_refused():
    original = access(workspace_id="ws")
    assert KgAccess.from_properties(original.to_properties("dev")) == original
    for bad in (None, {}, {"document_id": 7}, {"document_id": "7", "folder_path": "a"}, {"folder_path": "a"}):
        with pytest.raises(KgAccessError):
            KgAccess.from_properties(bad)


def test_filter_allowed_drops_denied_and_unreadable_rows_never_passes_them():
    rows = [access().to_properties("dev"), access(document_id=8, folder_path="clients/kumar").to_properties("dev"),
            {"document_id": 9}, {"folder_path": "clients/raja"}, {}]
    kept, dropped = filter_allowed(rows, AccessScope(folders=("clients/raja",)))
    assert [row["document_id"] for row in kept] == [7] and dropped == 4
    assert filter_allowed(rows, None) == ([], 5)
    assert filter_allowed(rows, DENY_ALL) == ([], 5)
    kept_all, dropped_all = filter_allowed(rows, UNRESTRICTED)
    assert len(kept_all) == 2 and dropped_all == 3            # unreadable rows are dropped even for admin: no metadata, no result


def test_cypher_predicate_unrestricted_adds_nothing_and_denials_close():
    assert access_cypher(UNRESTRICTED) == ("", {})
    assert access_cypher(DENY_ALL) == (" AND false", {})
    assert access_cypher(None) == (" AND false", {})


def test_cypher_predicate_uses_parameters_only():
    scope = AccessScope(folders=("clients/raja", "clients/kumar"), case_numbers=("WP 12/2024",), document_ids=(7, 9))
    text, params = access_cypher(scope, "c")
    assert params == {"a_folder_0": "clients/raja", "a_folder_prefix_0": "clients/raja/", "a_folder_1": "clients/kumar",
                      "a_folder_prefix_1": "clients/kumar/", "a_cases": ["WP 12/2024"], "a_documents": [7, 9]}
    for value in ("clients", "raja", "kumar", "WP 12", "7", "9"):
        assert value not in text.replace("a_folder", "").replace("a_cases", "").replace("a_documents", "")
    assert "c.folder_path" in text and "c.document_id IN $a_documents" in text and "$a_cases" in text
    assert text.startswith(" AND (") and text.endswith(")")


def test_cypher_predicate_rejects_a_hostile_alias():
    with pytest.raises(ValueError):
        access_cypher(AccessScope(folders=("a",)), "n) DETACH DELETE (m")


def test_cypher_predicate_cannot_be_injected_through_a_folder_name():
    hostile = "x' OR 1=1 //"
    text, params = access_cypher(AccessScope(folders=(hostile,)))
    assert hostile not in text and hostile in params.values()
