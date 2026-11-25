import re

import pytest

from app.kg.graphstore import schema
from tests.fake_neo4j import FakeDriver

SPEC_LABELS = {"Entity", "LegalConcept", "Statute", "Section", "Case", "Court", "Jurisdiction", "Document", "Chunk", "Amendment", "Definition",
               "Party", "Date", "Topic"}
SPEC_RELATIONSHIPS = {"MENTIONED_IN", "DEFINED_BY", "HAS_SECTION", "CITED_BY", "INTERPRETS", "DECIDED", "GOVERNS", "CONTAINS", "AMENDS",
                      "DEFINED_IN", "COVERED_BY", "SUPPORTS", "CONFLICTS_WITH"}


def test_the_schema_has_exactly_the_agreed_labels_and_relationships():
    assert set(schema.NODE_LABELS) == SPEC_LABELS
    assert set(schema.RELATIONSHIP_TYPES) == SPEC_RELATIONSHIPS
    assert schema.SCHEMA_VERSION == 1


def test_access_lives_on_chunks_and_edges_never_on_shared_nodes():
    for required in (schema.REQUIRED_NODE_PROPERTIES["Chunk"], schema.REQUIRED_RELATIONSHIP_PROPERTIES, schema.REQUIRED_STRUCTURAL_PROPERTIES):
        for prop in ("document_id", "folder_path", "case_numbers", "access_scope", "kg_env"):
            assert prop in required
    for kind in ("Entity", "Document"):
        forbidden = set(schema.SHARED_NODE_FORBIDDEN) - ({"document_id"} if kind == "Document" else set())
        assert not forbidden & set(schema.REQUIRED_NODE_PROPERTIES[kind])
        assert "kg_env" in schema.REQUIRED_NODE_PROPERTIES[kind]
    assert "workspace_id" not in schema.REQUIRED_NODE_PROPERTIES["Chunk"] and "tenant_id" not in schema.REQUIRED_NODE_PROPERTIES["Chunk"]
    assert {"workspace_id", "tenant_id"} <= set(schema.OPTIONAL_NODE_PROPERTIES)
    for prop in ("id", "canonical_name", "name_variants", "language", "confidence", "extraction_version", "status", "provenance_count"):
        assert prop in schema.REQUIRED_NODE_PROPERTIES["Entity"]
    for prop in ("relationship_id", "evidence_chunk_id", "evidence_quote", "source_document_id", "source_chunk_id", "char_start", "char_end"):
        assert prop in schema.REQUIRED_RELATIONSHIP_PROPERTIES


def test_every_statement_is_idempotent_and_free_of_data():
    statements = schema.statements()
    assert statements and all(" IF NOT EXISTS " in s for s in statements)
    assert all(s.startswith(("CREATE CONSTRAINT", "CREATE INDEX")) for s in statements)
    assert not any(re.search(r"\$|\bDELETE\b|\bDROP\b|\bSET\b", s) for s in statements)


def test_uniqueness_constraints_come_before_indexes():
    statements = schema.statements()
    last_constraint = max(i for i, s in enumerate(statements) if s.startswith("CREATE CONSTRAINT"))
    first_index = min(i for i, s in enumerate(statements) if s.startswith("CREATE INDEX"))
    assert last_constraint < first_index


def test_required_constraints_and_indexes_exist():
    text = "\n".join(schema.statements())
    for label, prop in (("Entity", "id"), ("Chunk", "id"), ("Document", "id")):
        assert f"(n:{label}) REQUIRE n.{prop} IS UNIQUE" in text
    for prop in ("workspace_id", "tenant_id", "canonical_name", "language", "status", "effective_from", "effective_to", "kg_env"):
        assert f"(n:Entity) ON (n.{prop})" in text
    for prop in ("document_id", "folder_path"):
        assert f"(n:Chunk) ON (n.{prop})" in text
    assert "(n:Entity) ON (n.folder_path)" not in text and "(n:Entity) ON (n.document_id)" not in text     # no access data on shared entities
    for relationship in SPEC_RELATIONSHIPS:
        assert f"()-[r:{relationship}]-() ON (r.kg_env)" in text and f"ON (r.document_id)" in text


def test_names_in_statements_are_whitelisted():
    for statement in schema.statements():
        for name in re.findall(r"\(n:(\w+)\)", statement):
            assert name in set(schema.NODE_LABELS) | {schema.META_LABEL}
        for name in re.findall(r"\[r:(\w+)\]", statement):
            assert name in SPEC_RELATIONSHIPS


def test_check_name_rejects_anything_outside_the_whitelist():
    assert schema.check_name("Case", schema.NODE_LABELS) == "Case"
    for bad in ("Case) DETACH DELETE (x", "case", "Unknown", "", "Case ", "A" * 60):
        with pytest.raises(ValueError):
            schema.check_name(bad, schema.NODE_LABELS)


@pytest.mark.parametrize("relationship,source,target,expected", [
    ("MENTIONED_IN", {"Entity", "Party"}, {"Chunk"}, True),
    ("HAS_SECTION", {"Entity", "Statute"}, {"Entity", "Section"}, True),
    ("HAS_SECTION", {"Entity", "Section"}, {"Entity", "Statute"}, False),
    ("CONTAINS", {"Document"}, {"Chunk"}, True),
    ("CONTAINS", {"Chunk"}, {"Document"}, False),
    ("CITED_BY", {"Case"}, {"Chunk"}, True),
    ("CONFLICTS_WITH", {"Chunk"}, {"Chunk"}, True),
    ("MADE_UP", {"Chunk"}, {"Chunk"}, False),
])
def test_relationships_are_only_allowed_between_the_right_labels(relationship, source, target, expected):
    assert schema.relationship_allowed(relationship, source, target) is expected


def test_fingerprint_is_stable_and_versioned():
    assert schema.schema_fingerprint() == schema.schema_fingerprint() and len(schema.schema_fingerprint()) == 16


def test_ensure_schema_issues_each_statement_once_as_autocommit():
    driver = FakeDriver()
    with driver.session() as session:
        issued = schema.ensure_schema(session)
    assert issued == len(schema.statements())
    assert [query for query, _params in driver.autocommit] == schema.statements()
    assert driver.committed == []                      # nothing but schema statements, no data


def test_running_ensure_schema_twice_issues_the_same_idempotent_statements():
    driver = FakeDriver()
    with driver.session() as session:
        schema.ensure_schema(session)
        schema.ensure_schema(session)
    queries = [query for query, _params in driver.autocommit]
    assert queries[: len(queries) // 2] == queries[len(queries) // 2:]


def test_record_version_sends_values_only_as_parameters():
    driver = FakeDriver()
    with driver.session() as session:
        schema.record_version(session, "dev", "2026-11-24T10:00:00Z")
    (query, params), = driver.autocommit
    assert params == {"version": 1, "fingerprint": schema.schema_fingerprint(), "kg_env": "dev", "now": "2026-11-24T10:00:00Z"}
    assert query.startswith("MERGE (m:SchemaMeta") and "dev" not in query and "2026" not in query
