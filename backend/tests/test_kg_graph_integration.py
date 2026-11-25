"""The write path and the access-filtered Cypher against a REAL, DISPOSABLE Neo4j. Skipped unless KG_TEST_NEO4J_URI and KG_TEST_NEO4J_PASSWORD are set
(point them at a throwaway container, never at the dev or any real graph: the test deletes everything in its own kg_env 'itest' at the start)."""
import os

import pytest

from app.kg.access import KgAccess, access_cypher
from app.kg.graphstore import schema, writer
from app.kg.payload import build_chunk_payload, entity_rows
from app.kg.resolve import Resolver
from app.kg.validate import validate
from app.search.access import DENY_ALL, UNRESTRICTED, AccessScope
from tests.kg_ingest_helpers import EN_TEXT, MIXED_TEXT, TA_ACT, TA_TEXT, reply_en, reply_mixed, reply_ta

URI, PASSWORD = os.environ.get("KG_TEST_NEO4J_URI"), os.environ.get("KG_TEST_NEO4J_PASSWORD")
pytestmark = pytest.mark.skipif(not (URI and PASSWORD), reason="needs a disposable Neo4j (KG_TEST_NEO4J_URI / KG_TEST_NEO4J_PASSWORD)")
ENV = "itest"
NOW = "2026-11-24T10:00:00+00:00"


@pytest.fixture(scope="module")
def graph():
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(URI, auth=("neo4j", PASSWORD))
    driver.verify_connectivity()
    with driver.session() as session:
        session.run("MATCH (n) WHERE n.kg_env = $env DETACH DELETE n", env=ENV).consume()
        schema.ensure_schema(session)
    yield driver
    with driver.session() as session:
        session.run("MATCH (n) WHERE n.kg_env = $env DETACH DELETE n", env=ENV).consume()
    driver.close()


def payloads(drop_entity: bool = False):
    resolver = Resolver(ENV)
    built = []
    for chunk_id, document_id, folder, text, reply, language in (
            (1, 7, "clients/raja", EN_TEXT, reply_en(), "en"), (2, 7, "clients/raja", TA_TEXT, reply_ta(), "ta"),
            (3, 9, "clients/kumar", MIXED_TEXT, reply_mixed(), "mixed")):
        if drop_entity and chunk_id == 1:
            reply = {"entities": reply["entities"][:3], "relationships": reply["relationships"][:1]}
            reply["relationships"] = [r for r in reply["relationships"] if r["target"] in ("e1", "e2", "e3", "CHUNK")]
        access = KgAccess.build(document_id, folder, [])
        built.append(build_chunk_payload(chunk_id, document_id, "h" * 64, language, access, validate(reply, text), resolver, "test", NOW))
    ids = {e for p in built for e in p.entity_ids}
    return built, entity_rows(resolver, ids, "test", NOW)


def write(graph, built, rows):
    with graph.session() as session:
        return writer.write_batch(session, built, rows, ENV)


def count(graph, query, **params):
    with graph.session() as session:
        return session.run(query, env=ENV, **params).single()[0]


def test_schema_is_idempotent(graph):
    with graph.session() as session:
        assert schema.ensure_schema(session) == len(schema.statements())
        schema.record_version(session, ENV, NOW)
    assert count(graph, "MATCH (m:SchemaMeta {id: 'kg'}) RETURN m.schema_version") == 1


def snapshot(graph):
    return (count(graph, "MATCH (n) WHERE n.kg_env = $env RETURN count(n)"),
            count(graph, "MATCH ()-[r]->() WHERE r.kg_env = $env RETURN count(r)"),
            sorted(count(graph, "MATCH ()-[r]->() WHERE r.kg_env = $env RETURN collect(r.relationship_id)")))


def test_write_creates_the_graph_and_a_rewrite_changes_nothing(graph):
    built, rows = payloads()
    first = write(graph, built, rows)
    before = snapshot(graph)
    second = write(graph, built, rows)
    assert snapshot(graph) == before and first["entities_in_batch"] == second["entities_in_batch"]
    assert first["entity_nodes_created"] > 0 and second["entity_nodes_created"] == 0                           # no duplicate entities
    assert count(graph, "MATCH (c:Chunk) WHERE c.kg_env = $env RETURN count(c)") == 3
    assert count(graph, "MATCH (d:Document) WHERE d.kg_env = $env RETURN count(d)") == 2


def test_shared_entities_exist_once_and_carry_no_access_data(graph):
    write(graph, *payloads())
    assert count(graph, "MATCH (e:Entity:Statute) WHERE e.kg_env = $env RETURN count(e)") == 1                 # English, Tamil and mixed merged by alias
    assert count(graph, "MATCH (e:Entity) WHERE e.kg_env = $env AND (e.folder_path IS NOT NULL OR e.case_numbers IS NOT NULL OR e.access_scope IS NOT NULL OR e.document_id IS NOT NULL) RETURN count(e)") == 0
    assert count(graph, "MATCH (d:Document) WHERE d.kg_env = $env AND (d.folder_path IS NOT NULL OR d.access_scope IS NOT NULL) RETURN count(d)") == 0
    variants = count(graph, "MATCH (e:Entity:Statute) WHERE e.kg_env = $env RETURN e.name_variants")
    assert sorted(variants) == sorted({"Hindu Marriage Act, 1955", TA_ACT})                                       # both spellings kept, once each
    assert count(graph, "MATCH ()-[r]->() WHERE r.kg_env = $env AND (r.folder_path IS NULL OR r.access_scope IS NULL OR r.document_id IS NULL) RETURN count(r)") == 0


def test_provenance_count_matches_the_evidence_edges(graph):
    write(graph, *payloads())
    assert count(graph, "MATCH (e:Entity) WHERE e.kg_env = $env AND e.provenance_count <> size([(e)-[m:MENTIONED_IN]->() | m]) RETURN count(e)") == 0


def test_the_access_filter_is_applied_before_traversal_and_fails_closed(graph):
    write(graph, *payloads())
    statute = count(graph, "MATCH (e:Entity:Statute) WHERE e.kg_env = $env RETURN e.id")

    def visible(scope):
        clause, params = access_cypher(scope, "r")
        with graph.session() as session:
            rows = session.run(f"MATCH (e:Entity {{id: $id}})-[r:MENTIONED_IN]->(c:Chunk) WHERE r.kg_env = $env{clause} RETURN DISTINCT c.chunk_id AS id",
                               id=statute, env=ENV, **params)
            return sorted(row["id"] for row in rows)

    assert visible(UNRESTRICTED) == [1, 2, 3]
    assert visible(AccessScope(folders=("clients/raja",))) == [1, 2]
    assert visible(AccessScope(folders=("clients/kumar",))) == [3]
    assert visible(AccessScope(document_ids=(9,))) == [3]
    assert visible(AccessScope(folders=("clients/raj",))) == []                      # a name prefix is not a parent folder
    assert visible(DENY_ALL) == [] and visible(None) == []


def test_rewriting_a_chunk_replaces_its_evidence_and_removes_orphaned_entities(graph):
    write(graph, *payloads())
    before_entities = count(graph, "MATCH (e:Entity) WHERE e.kg_env = $env RETURN count(e)")
    result = write(graph, *payloads(drop_entity=True))
    assert result["edges_replaced"] > 0
    after = count(graph, "MATCH (e:Entity) WHERE e.kg_env = $env RETURN count(e)")
    assert after <= before_entities
    assert count(graph, "MATCH (e:Entity) WHERE e.kg_env = $env AND NOT EXISTS { (e)--() } RETURN count(e)") == 0   # no orphans left behind
    assert count(graph, "MATCH (e:Entity:Case) WHERE e.kg_env = $env RETURN count(e)") == 0                       # the dropped case is gone
    write(graph, *payloads())                                                                                     # restored by re-ingesting
    assert count(graph, "MATCH (e:Entity:Case) WHERE e.kg_env = $env RETURN count(e)") == 1


def test_a_batch_that_fails_verification_leaves_the_graph_exactly_as_it_was(graph):
    write(graph, *payloads())
    before = snapshot(graph)
    built, rows = payloads(drop_entity=True)                 # a DIFFERENT extraction for chunk 1, which would replace its evidence...
    original = writer.VERIFY_COUNTS
    try:
        writer.VERIFY_COUNTS = original.replace("count(r) AS edges", "count(r) + 1 AS edges")       # ...but the read-back is made to disagree
        with pytest.raises(writer.IngestError):
            write(graph, built, rows)
    finally:
        writer.VERIFY_COUNTS = original
    assert snapshot(graph) == before                         # the transaction rolled back: the old evidence is still there
