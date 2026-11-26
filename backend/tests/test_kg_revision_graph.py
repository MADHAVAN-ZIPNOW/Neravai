"""The graph revision on a REAL, DISPOSABLE Neo4j: node and relationship creation, update and deletion move it exactly once; writing the same data again does not;
a batch that fails verification rolls back with its bump. Skipped unless KG_TEST_NEO4J_URI and KG_TEST_NEO4J_PASSWORD are set (a throwaway container only:
every test deletes everything in its own kg_env 'itest-rev' first)."""
import copy
import os

import pytest

from app.kg.access import KgAccess
from app.kg.graphstore import driver as graph_driver, revision, schema, writer
from app.kg.payload import build_chunk_payload, entity_rows
from app.kg.resolve import Resolver
from app.kg.validate import validate
from app.rag.cache import kg_state
from tests.kg_ingest_helpers import EN_TEXT, reply_en

URI, PASSWORD = os.environ.get("KG_TEST_NEO4J_URI"), os.environ.get("KG_TEST_NEO4J_PASSWORD")
pytestmark = pytest.mark.skipif(not (URI and PASSWORD), reason="needs a disposable Neo4j (KG_TEST_NEO4J_URI / KG_TEST_NEO4J_PASSWORD)")
ENV = "itest-rev"
T1, T2 = "2026-11-24T10:00:00+00:00", "2026-11-25T18:30:00+00:00"
QUOTE = "Madras High Court interpreted Section 13(1) of the Hindu Marriage Act, 1955 in Savitri v. Govind Singh"


@pytest.fixture(scope="module")
def graph():
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(URI, auth=("neo4j", PASSWORD))
    driver.verify_connectivity()
    with driver.session() as session:
        schema.ensure_schema(session)
    graph_driver.reset_for_tests(driver)
    yield driver
    graph_driver.reset_for_tests(None)
    with driver.session() as session:
        session.run("MATCH (n) WHERE n.kg_env = $env DETACH DELETE n", env=ENV).consume()
    driver.close()


@pytest.fixture(autouse=True)
def empty_graph(graph):
    with graph.session() as session:
        session.run("MATCH (n) WHERE n.kg_env = $env DETACH DELETE n", env=ENV).consume()
    kg_state.forget()


def reply(**changes):
    """The English reply, optionally changed: confidence of the statute, an extra DECIDED relationship, or without the case entity."""
    data = copy.deepcopy(reply_en())
    if "statute_confidence" in changes:
        data["entities"][0]["confidence"] = changes["statute_confidence"]
    if changes.get("decided"):
        data["relationships"].append({"type": "DECIDED", "source": "e3", "target": "e4", "quote": QUOTE, "confidence": 0.7, "uncertain": False})
    if changes.get("without_case"):
        data["entities"] = [e for e in data["entities"] if e["id"] != "e4"]
        data["relationships"] = [r for r in data["relationships"] if "e4" not in (r["source"], r["target"])]
    return data


def write(graph, now=T1, **changes):
    resolver = Resolver(ENV)
    payload = build_chunk_payload(1, 7, "h" * 64, "en", KgAccess.build(7, "clients/raja", []), validate(reply(**changes), EN_TEXT), resolver, "test", now)
    rows = entity_rows(resolver, set(payload.entity_ids), "test", now)
    with graph.session() as session:
        return writer.write_batch(session, [payload], rows, ENV)


def current(graph):
    with graph.session() as session:
        return revision.read(session, ENV)


def count(graph, query, **params):
    with graph.session() as session:
        return session.run(query, env=ENV, **params).single()[0]


def entities(graph):
    return count(graph, "MATCH (e:Entity) WHERE e.kg_env = $env RETURN count(e)")


def relationships(graph, kind):
    return count(graph, f"MATCH ()-[r:{kind}]->() WHERE r.kg_env = $env RETURN count(r)")


# ---- creation, update, no change --------------------------------------------------------------------------------------------------------

def test_a_graph_with_no_revision_reads_zero(graph):
    assert current(graph) == 0


def test_creating_nodes_and_relationships_moves_the_revision_to_one(graph):
    counts = write(graph)
    assert counts["graph_changed"] == 1 and current(graph) == 1
    assert entities(graph) == 4 and relationships(graph, "HAS_SECTION") == 1


def test_writing_the_same_data_again_does_not_move_the_revision_even_though_timestamps_differ(graph):
    write(graph, T1)
    before_updated = count(graph, "MATCH (c:Chunk {id: 'itest-rev:c:1'}) RETURN c.updated_at")
    counts = write(graph, T2)
    assert "graph_changed" not in counts and current(graph) == 1
    assert before_updated == T1 and count(graph, "MATCH (c:Chunk {id: 'itest-rev:c:1'}) RETURN c.updated_at") == T2  # the write really happened, with a new time


def test_updating_a_node_and_its_edges_moves_the_revision_again(graph):
    write(graph, statute_confidence=0.95)
    assert current(graph) == 1
    counts = write(graph, T2, statute_confidence=0.99)
    assert counts["graph_changed"] == 1 and current(graph) == 2
    assert count(graph, "MATCH (e:Statute) WHERE e.kg_env = $env RETURN e.confidence") == 0.99
    assert "graph_changed" not in write(graph, T2, statute_confidence=0.99) and current(graph) == 2


# ---- relationship creation and deletion -------------------------------------------------------------------------------------------------

def test_creating_then_deleting_a_relationship_each_moves_the_revision(graph):
    write(graph)
    assert relationships(graph, "DECIDED") == 0 and current(graph) == 1
    assert write(graph, decided=True)["graph_changed"] == 1
    assert relationships(graph, "DECIDED") == 1 and current(graph) == 2
    assert write(graph)["graph_changed"] == 1  # the extraction no longer finds it: the old evidence edge is replaced, not kept
    assert relationships(graph, "DECIDED") == 0 and current(graph) == 3


# ---- node deletion ----------------------------------------------------------------------------------------------------------------------

def test_an_entity_left_without_evidence_is_deleted_and_that_moves_the_revision(graph):
    write(graph)
    assert entities(graph) == 4 and current(graph) == 1
    counts = write(graph, T2, without_case=True)
    assert counts["orphan_entities_deleted"] == 1 and counts["graph_changed"] == 1
    assert entities(graph) == 3 and count(graph, "MATCH (e:Case) WHERE e.kg_env = $env RETURN count(e)") == 0 and current(graph) == 2


# ---- failure ----------------------------------------------------------------------------------------------------------------------------

def test_a_batch_that_fails_verification_rolls_back_data_and_revision_together(graph, monkeypatch):
    write(graph, statute_confidence=0.95)
    monkeypatch.setattr(writer, "VERIFY_COUNTS", "RETURN 0 AS chunks, 0 AS edges")  # verification can no longer pass
    with pytest.raises(writer.IngestError):
        write(graph, T2, statute_confidence=0.6, decided=True)
    assert current(graph) == 1 and relationships(graph, "DECIDED") == 0
    assert count(graph, "MATCH (e:Statute) WHERE e.kg_env = $env RETURN e.confidence") == 0.95
    monkeypatch.undo()
    assert write(graph, T2, statute_confidence=0.6, decided=True)["graph_changed"] == 1 and current(graph) == 2  # and the same change succeeds afterwards


# ---- what the API workers read ----------------------------------------------------------------------------------------------------------

def test_the_cache_side_reads_the_same_revision_and_sees_a_change_after_forgetting(graph, monkeypatch):
    monkeypatch.setenv("KG_REVISION_CACHE_SECONDS", "30")
    assert kg_state.graph_revision(ENV) == 0
    write(graph)
    assert kg_state.graph_revision(ENV) == 0  # remembered for a moment (another worker's view)...
    kg_state.forget(ENV)
    assert kg_state.graph_revision(ENV) == current(graph) == 1  # ...and exact as soon as it is read again
    monkeypatch.setenv("KG_REVISION_CACHE_SECONDS", "0")
    write(graph, decided=True)
    assert kg_state.graph_revision(ENV) == 2
