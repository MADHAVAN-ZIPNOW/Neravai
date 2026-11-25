"""The Neo4j writer against the recording fake driver: parameters only, whitelisted names, replace-not-duplicate, verified before commit."""
import json

import pytest

from app.kg.graphstore import writer
from app.kg.graphstore.writer import IngestError, edge_statement, entity_statement, write_batch
from app.kg.payload import build_chunk_payload, entity_rows
from app.kg.resolve import Resolver
from app.kg.access import KgAccess
from app.kg.validate import validate
from tests.fake_neo4j import FakeDriver
from tests.kg_ingest_helpers import EN_TEXT, TA_TEXT, reply_en, reply_ta

NOW = "2026-11-24T10:00:00+00:00"


def build(chunk_ids=(1, 2)):
    resolver = Resolver("dev")
    access = KgAccess.build(7, "clients/raja", ["WP 12/2024"])
    payloads = []
    for chunk_id in chunk_ids:
        text, reply, language = (EN_TEXT, reply_en(), "en") if chunk_id % 2 else (TA_TEXT, reply_ta(), "ta")
        payloads.append(build_chunk_payload(chunk_id, 7, "h" * 64, language, access, validate(reply, text), resolver, "scripted/test", NOW))
    ids = {e for p in payloads for e in p.entity_ids}
    return payloads, entity_rows(resolver, ids, "scripted/test", NOW)


def responder_for(payloads, chunks=None, edges=None, missing=0, leaked=0):
    expected_edges = len({e.properties["relationship_id"] for p in payloads for e in p.edges})

    def respond(query, params):
        if query == writer.VERIFY_COUNTS:
            return [{"chunks": len(payloads) if chunks is None else chunks, "edges": expected_edges if edges is None else edges}]
        if query == writer.VERIFY_EDGE_ACCESS:
            return [{"missing": missing}]
        if query == writer.VERIFY_ENTITY_CLEAN:
            return [{"leaked": leaked}]
        return []
    return respond


def run(payloads, rows, **kwargs):
    driver = FakeDriver(responder_for(payloads, **kwargs))
    with driver.session() as session:
        counts = write_batch(session, payloads, rows, "dev")
    return driver, counts


def test_a_batch_is_one_transaction_that_verifies_before_it_commits():
    payloads, rows = build()
    driver, counts = run(payloads, rows)
    assert len(driver.committed) == 1 and driver.rolled_back == []
    assert counts["entities_in_batch"] == len({e for p in payloads for e in p.entity_ids}) and counts["edges_in_batch"] > 0
    queries = [q for q, _ in driver.committed[0]]
    assert queries.index(writer.DELETE_STALE_EDGES) < queries.index(writer.MERGE_CHUNKS) < queries.index(writer.VERIFY_COUNTS)
    assert queries[-3:] == [writer.VERIFY_COUNTS, writer.VERIFY_EDGE_ACCESS, writer.VERIFY_ENTITY_CLEAN]


def test_data_travels_only_as_parameters_never_inside_the_query_text():
    payloads, rows = build()
    driver, _ = run(payloads, rows)
    text = "\n".join(q for q, _ in driver.committed[0])
    for payload in payloads:
        for edge in payload.edges:
            quote = edge.properties.get("evidence_quote")
            assert not quote or quote not in text
    assert "clients/raja" not in text and "Madras" not in text and "dev:" not in text
    assert all("$" in q for q, _ in driver.committed[0] if "MERGE" in q)


def test_the_same_payload_written_twice_issues_identical_statements_and_parameters():
    payloads, rows = build()
    first, _ = run(payloads, rows)
    second, _ = run(payloads, rows)
    assert json.dumps(first.committed, sort_keys=True, default=str) == json.dumps(second.committed, sort_keys=True, default=str)


def test_every_merge_is_by_deterministic_id_and_old_evidence_is_replaced_not_added_to():
    payloads, rows = build()
    driver, _ = run(payloads, rows)
    statements = {q: p for q, p in driver.committed[0]}
    assert "MERGE (c:Chunk {id: row.id})" in writer.MERGE_CHUNKS and "MERGE (d:Document {id: row.id})" in writer.MERGE_DOCUMENTS
    delete_params = statements[writer.DELETE_STALE_EDGES]
    assert delete_params == {"chunk_ids": [1, 2], "kg_env": "dev"}
    assert all("MERGE (a)-[r:" in q and "relationship_id: row.relationship_id" in q for q, _ in driver.committed[0] if q.startswith("UNWIND $rows AS row MATCH"))


def test_entities_are_merged_with_unioned_variants_and_never_carry_access():
    payloads, rows = build()
    driver, _ = run(payloads, rows)
    entity_queries = [(q, p) for q, p in driver.committed[0] if q.startswith("UNWIND $rows AS row MERGE (e:Entity")]
    assert entity_queries and all("reduce(acc = []" in q for q, _ in entity_queries)
    for _, params in entity_queries:
        for row in params["rows"]:
            assert not any(key in row["base"] for key in ("folder_path", "case_numbers", "access_scope", "document_id"))


def test_a_failed_verification_rolls_the_whole_batch_back():
    payloads, rows = build()
    for kwargs, code in (({"chunks": 1}, "VERIFY_COUNTS_MISMATCH"), ({"edges": 1}, "VERIFY_COUNTS_MISMATCH"),
                         ({"missing": 2}, "VERIFY_EDGE_ACCESS_MISSING"), ({"leaked": 1}, "VERIFY_ENTITY_HAS_ACCESS")):
        driver = FakeDriver(responder_for(payloads, **kwargs))
        with pytest.raises(IngestError) as error:
            with driver.session() as session:
                write_batch(session, payloads, rows, "dev")
        assert error.value.code == code and driver.committed == [] and len(driver.rolled_back) == 1


def test_a_batch_over_the_size_limit_or_with_the_wrong_environment_is_refused():
    payloads, rows = build(chunk_ids=range(1, writer.MAX_BATCH_CHUNKS + 2))
    with FakeDriver().session() as session:
        with pytest.raises(IngestError) as error:
            write_batch(session, payloads, rows, "dev")
        assert error.value.code == "BATCH_TOO_LARGE"
        small, small_rows = build()
        with pytest.raises(IngestError) as error:
            write_batch(session, small, small_rows, "prod")
        assert error.value.code == "ENVIRONMENT_MISMATCH"


def test_labels_and_relationship_types_are_whitelisted_before_they_reach_a_query():
    assert "SET e:Statute" in entity_statement("Statute") and "[r:HAS_SECTION" in edge_statement("HAS_SECTION", "Entity", "Entity")
    for bad in ("Statute) DETACH DELETE (x", "Person", ""):
        with pytest.raises(ValueError):
            entity_statement(bad)
    with pytest.raises(ValueError):
        edge_statement("DROP_ALL", "Entity", "Entity")
    with pytest.raises(ValueError):
        edge_statement("HAS_SECTION", "Entity) DETACH DELETE (n", "Entity")


def test_an_empty_batch_writes_nothing():
    driver = FakeDriver()
    with driver.session() as session:
        assert write_batch(session, [], [], "dev") == {}
    assert driver.committed == []
