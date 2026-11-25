"""Entity resolution, and the payload rules: deterministic ids, provenance on every edge, access on the chunk and edges only."""
import pytest

from app.kg.access import KgAccess
from app.kg.graphstore import schema
from app.kg.payload import build_chunk_payload, entity_rows
from app.kg.resolve import Resolver, entity_id
from app.kg.validate import validate
from tests.kg_ingest_helpers import EN_TEXT, MIXED_TEXT, TA_ACT, TA_TEXT, reply_en, reply_mixed, reply_ta

NOW = "2026-11-24T10:00:00+00:00"
ACCESS = KgAccess.build(7, "clients/raja", ["WP 12/2024"])


# ---- resolution ----------------------------------------------------------------------------------------------------------------------
def test_exact_normalized_and_alias_matches_merge_and_are_counted():
    resolver = Resolver("dev")
    first = resolver.resolve("Statute", "Hindu Marriage Act, 1955", 0.9)
    assert resolver.resolve("Statute", "Hindu Marriage Act, 1955", 0.8) == first                    # exact
    assert resolver.resolve("Statute", "the HINDU MARRIAGE ACT", 0.8) == first                      # normalized
    assert resolver.resolve("Statute", "HMA", 0.8) == first                                         # alias
    assert resolver.resolve("Statute", TA_ACT, 0.95) == first                                       # Tamil alias
    assert resolver.merged == {"exact": 1, "normalized": 1, "alias": 2, "fuzzy": 0}
    entity = resolver.entities[first]
    assert entity.canonical_name == "Hindu Marriage Act" and entity.language == "mixed" and entity.confidence == 0.95
    assert {"HMA", TA_ACT, "Hindu Marriage Act, 1955"} <= entity.variants and entity.mentions == 5


def test_original_names_are_preserved_as_variants():
    resolver = Resolver("dev")
    resolver.resolve("Court", "Madras High Court", 0.9)
    resolver.resolve("Court", "madras high court", 0.9)
    (entity,) = resolver.entities.values()
    assert entity.variants == {"Madras High Court", "madras high court"}


def test_high_risk_entities_are_never_merged_on_similarity():
    resolver = Resolver("dev")
    a = resolver.resolve("Case", "Savitri v. Govind Singh", 0.9)
    b = resolver.resolve("Case", "Savitri vs. Govind Singh", 0.9)
    assert a != b and resolver.merged["fuzzy"] == 0
    assert [c.kind for c in resolver.conflicts] == ["fuzzy_candidate"]                             # flagged for review instead


def test_different_numbers_are_neither_merged_nor_flagged():
    resolver = Resolver("dev")
    assert resolver.resolve("Section", "Section 13", 0.9) != resolver.resolve("Section", "Section 138", 0.9)
    assert resolver.conflicts == []


def test_fuzzy_merge_is_limited_to_low_risk_labels_and_a_high_ratio():
    resolver = Resolver("dev")
    a = resolver.resolve("LegalConcept", "irretrievable breakdown of marriage", 0.8)
    assert resolver.resolve("LegalConcept", "irretrievable breakdown of marriages", 0.8) == a
    assert resolver.merged["fuzzy"] == 1
    assert resolver.resolve("LegalConcept", "cruelty", 0.8) != a


def test_the_same_name_under_two_labels_is_a_type_conflict():
    resolver = Resolver("dev")
    resolver.resolve("Court", "Family Court Madurai", 0.9)
    resolver.resolve("Jurisdiction", "Family Court Madurai", 0.9)
    assert [c.kind for c in resolver.conflicts] == ["type_conflict"] and len(resolver.entities) == 2


def test_ids_are_deterministic_and_environment_scoped():
    one, two = Resolver("dev"), Resolver("dev")
    assert one.resolve("Statute", "Hindu Marriage Act", 0.9) == two.resolve("Statute", "HMA", 0.5) == entity_id("dev", "Statute", "hindu marriage act")
    assert Resolver("prod").resolve("Statute", "Hindu Marriage Act", 0.9) != one.resolve("Statute", "Hindu Marriage Act", 0.9)


# ---- payloads ------------------------------------------------------------------------------------------------------------------------
def payload_for(text, reply, chunk_id=11, document_id=7, resolver=None, language="en"):
    resolver = resolver or Resolver("dev")
    validated = validate(reply, text)
    return build_chunk_payload(chunk_id, document_id, "h" * 64, language, ACCESS, validated, resolver, "scripted/test", NOW), resolver


def test_access_lives_on_the_chunk_and_every_edge_never_on_entities_or_documents():
    payload, resolver = payload_for(EN_TEXT, reply_en())
    for key in ("document_id", "folder_path", "case_numbers", "access_scope", "kg_env"):
        assert key in payload.chunk_properties
    assert all(key not in payload.document_properties for key in ("folder_path", "case_numbers", "access_scope"))
    assert len(payload.edges) == 1 + 4 + 3                                              # CONTAINS + MENTIONED_IN + extracted relationships
    for edge in payload.edges:
        for key in ("document_id", "folder_path", "case_numbers", "access_scope", "kg_env", "evidence_chunk_id", "source_chunk_id"):
            assert edge.properties[key] is not None
        assert edge.properties["folder_path"] == "clients/raja" and edge.properties["case_numbers"] == ["WP 12/2024"]
    for row in entity_rows(resolver, payload.entity_ids, "scripted/test", NOW):
        assert not any(key in row["properties"] for key in schema.SHARED_NODE_FORBIDDEN)


def test_a_shared_entity_is_reachable_only_through_chunks_with_their_own_access():
    resolver = Resolver("dev")
    first, _ = payload_for(EN_TEXT, reply_en(), chunk_id=1, document_id=7, resolver=resolver)
    other_access = KgAccess.build(9, "clients/kumar", [])
    second = build_chunk_payload(2, 9, "k" * 64, "en", other_access, validate(reply_en(), EN_TEXT), resolver, "scripted/test", NOW)
    assert first.entity_ids == second.entity_ids                                      # the same shared entities...
    mentions_first = {e.properties["folder_path"] for e in first.edges if e.type == "MENTIONED_IN"}
    mentions_second = {e.properties["folder_path"] for e in second.edges if e.type == "MENTIONED_IN"}
    assert mentions_first == {"clients/raja"} and mentions_second == {"clients/kumar"}   # ...each linked with its own chunk's access


def test_every_extracted_edge_has_provenance_quote_offsets_and_confidence():
    payload, _ = payload_for(EN_TEXT, reply_en())
    for edge in payload.edges:
        if edge.type == "CONTAINS":
            continue
        props = edge.properties
        assert props["evidence_quote"] and EN_TEXT[props["char_start"]:props["char_end"]].split() == props["evidence_quote"].split()
        assert 0.5 <= props["confidence"] <= 1 and props["extraction_version"] == "scripted/test" and props["status"] == "active"
        assert props["source_chunk_id"] == 11 and props["source_document_id"] == 7


def test_relationship_targets_are_the_chunk_or_a_resolved_entity():
    payload, _ = payload_for(EN_TEXT, reply_en())
    by_type = {e.type: e for e in payload.edges if e.type not in ("CONTAINS", "MENTIONED_IN")}
    assert by_type["CITED_BY"].target_kind == "Chunk" and by_type["CITED_BY"].target_id == payload.chunk_node_id
    assert by_type["HAS_SECTION"].target_kind == "Entity" and by_type["INTERPRETS"].source_kind == "Entity"


def test_building_the_same_payload_twice_gives_identical_ids_and_properties():
    one, _ = payload_for(EN_TEXT, reply_en())
    two, _ = payload_for(EN_TEXT, reply_en())
    assert [(e.type, e.source_id, e.target_id, e.properties) for e in one.edges] == [(e.type, e.source_id, e.target_id, e.properties) for e in two.edges]
    assert one.chunk_properties == two.chunk_properties


def test_edge_ids_differ_per_chunk_so_evidence_is_never_shared():
    resolver = Resolver("dev")
    a, _ = payload_for(EN_TEXT, reply_en(), chunk_id=1, resolver=resolver)
    b, _ = payload_for(EN_TEXT, reply_en(), chunk_id=2, resolver=resolver)
    assert not {e.properties["relationship_id"] for e in a.edges} & {e.properties["relationship_id"] for e in b.edges}


def test_the_environment_is_on_every_id_and_property():
    payload, resolver = payload_for(EN_TEXT, reply_en())
    assert payload.chunk_node_id.startswith("dev:") and payload.document_node_id.startswith("dev:")
    assert all(e.properties["kg_env"] == "dev" and e.properties["relationship_id"].startswith("dev:") for e in payload.edges)
    assert all(row["id"].startswith("dev:") for row in entity_rows(resolver, payload.entity_ids, "v", NOW))


def test_tamil_and_mixed_payloads_keep_original_script_names():
    resolver = Resolver("dev")
    ta, _ = payload_for(TA_TEXT, reply_ta(), chunk_id=3, resolver=resolver, language="ta")
    mixed, _ = payload_for(MIXED_TEXT, reply_mixed(), chunk_id=4, resolver=resolver, language="mixed")
    rows = {r["properties"]["canonical_name"]: r["properties"] for r in entity_rows(resolver, ta.entity_ids | mixed.entity_ids, "v", NOW)}
    act = rows["Hindu Marriage Act"]
    assert TA_ACT in act["name_variants"] and "Hindu Marriage Act, 1955" in act["name_variants"] and act["language"] == "mixed"
    assert any(row["language"] == "ta" for row in rows.values())
    assert ta.chunk_properties["language"] == "ta" and mixed.chunk_properties["language"] == "mixed"


def test_schema_refuses_access_on_a_shared_node_and_missing_required_properties():
    with pytest.raises(schema.SchemaViolation) as error:
        schema.check_properties("Entity", {"id": "x", "folder_path": "clients/raja"})
    assert error.value.code == "SHARED_NODE_HAS_ACCESS"
    with pytest.raises(schema.SchemaViolation) as error:
        schema.check_properties("Chunk", {"id": "x"})
    assert error.value.code == "SCHEMA_PROPERTY_MISSING"
    with pytest.raises(schema.SchemaViolation):
        schema.check_properties("Relationship", {"relationship_id": "x"}, "MENTIONED_IN")
    with pytest.raises(schema.SchemaViolation):
        schema.check_properties("Unknown", {})
