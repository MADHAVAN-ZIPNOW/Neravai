"""Graph change tracking: the fingerprint of the touched graph, the revision bump inside the batch transaction, and the cache hook that follows a committed,
really-changed batch. Against the recording fake driver (the Cypher itself is checked on a real Neo4j in test_kg_revision_graph.py)."""
from types import SimpleNamespace

import pytest

from app.kg.graphstore import revision, writer
from app.kg.graphstore.writer import IngestError, write_batch
from app.kg.ingest import Ingestor
from app.kg.payload import build_chunk_payload
from app.kg.report import IngestReport
from app.kg.resolve import Resolver
from app.kg.access import KgAccess
from app.kg.validate import validate
from tests.fake_neo4j import FakeDriver
from tests.kg_ingest_helpers import EN_TEXT, TA_TEXT, reply_en, reply_ta
from tests.test_kg_writer import NOW, build, responder_for


# ---- the fingerprint --------------------------------------------------------------------------------------------------------------------

def node(node_id, label="Entity", **props):
    return {"id": node_id, "labels": [label], "props": {"id": node_id, "confidence": 0.9, "name_variants": ["a", "b"], "created_at": "t1", "updated_at": "t1",
                                                         "extraction_version": "v1", **props}}


def edge(kind, source, target, **props):
    return {"type": kind, "source": source, "target": target, "props": {"relationship_id": f"{kind}:{source}:{target}", "confidence": 0.8, "status": "active",
                                                                           "created_at": "t1", **props}}


BASE_NODES = [node("e1", "Statute"), node("c1", "Chunk")]
BASE_EDGES = [edge("MENTIONED_IN", "e1", "c1")]


def test_the_same_graph_has_the_same_fingerprint_whatever_the_order_or_timestamps():
    first = revision.fingerprint(BASE_NODES, BASE_EDGES)
    assert revision.fingerprint(list(reversed(BASE_NODES)), BASE_EDGES) == first
    assert revision.fingerprint(BASE_NODES, list(reversed(BASE_EDGES))) == first
    retimed = [node("e1", "Statute", created_at="t9", updated_at="t9", extraction_version="v2", name_variants=["b", "a"]), node("c1", "Chunk")]
    assert revision.fingerprint(retimed, [edge("MENTIONED_IN", "e1", "c1", created_at="t9")]) == first


@pytest.mark.parametrize("name, nodes, edges", [
    ("node created", BASE_NODES + [node("e2", "Court")], BASE_EDGES),
    ("node deleted", BASE_NODES[:1], BASE_EDGES),
    ("node property updated", [node("e1", "Statute", confidence=0.95), node("c1", "Chunk")], BASE_EDGES),
    ("name variant added", [node("e1", "Statute", name_variants=["a", "b", "c"]), node("c1", "Chunk")], BASE_EDGES),
    ("node label changed", [node("e1", "Case"), node("c1", "Chunk")], BASE_EDGES),
    ("relationship created", BASE_NODES, BASE_EDGES + [edge("CITED_BY", "e1", "c1")]),
    ("relationship deleted", BASE_NODES, []),
    ("relationship property updated", BASE_NODES, [edge("MENTIONED_IN", "e1", "c1", confidence=0.5)]),
    ("relationship moved", BASE_NODES, [edge("MENTIONED_IN", "e1", "c2")]),
    ("relationship retired", BASE_NODES, [edge("MENTIONED_IN", "e1", "c1", status="superseded")]),
])
def test_any_real_change_to_nodes_or_relationships_changes_the_fingerprint(name, nodes, edges):
    assert revision.fingerprint(nodes, edges) != revision.fingerprint(BASE_NODES, BASE_EDGES), name


def test_the_revision_node_reuses_the_existing_meta_label_so_the_schema_is_unchanged():
    from app.kg.graphstore import schema
    assert revision.READ_REVISION.startswith(f"MATCH (m:{schema.META_LABEL} ") and f"MERGE (m:{schema.META_LABEL} " in revision.BUMP_REVISION
    assert revision.revision_id("dev") == "revision:dev" and revision.revision_id("prod") != revision.revision_id("dev")
    assert not any("KgRevision" in s for s in schema.statements())


def test_reading_the_revision_gives_zero_for_a_graph_that_has_none_yet():
    class Session:
        def __init__(self, row):
            self.row, self.asked = row, []

        def run(self, query, **params):
            self.asked.append((query, params))
            return SimpleNamespace(single=lambda: self.row)
    assert revision.read(Session(None), "dev") == 0 and revision.read(Session({"revision": None}), "dev") == 0
    session = Session({"revision": 12})
    assert revision.read(session, "dev") == 12 and session.asked == [(revision.READ_REVISION, {"id": "revision:dev"})]


# ---- the writer -------------------------------------------------------------------------------------------------------------------------

def scripted(payloads, before, after, new_revision=7, **verify):
    """What the touched-graph queries return before the writer runs its deletes and merges, and after (the orphan delete is the last write)."""
    base = responder_for(payloads, **verify)
    state = {"phase": "before"}

    def respond(query, params):
        if query == writer.DELETE_ORPHANS:
            state["phase"] = "after"
        if query == revision.TOUCHED_NODES:
            return (before if state["phase"] == "before" else after)[0]
        if query == revision.TOUCHED_EDGES:
            return (before if state["phase"] == "before" else after)[1]
        if query == revision.BUMP_REVISION:
            return [{"revision": new_revision}]
        return base(query, params)
    return respond


def write(payloads, rows, before, after, **verify):
    driver = FakeDriver(scripted(payloads, before, after, **verify))
    with driver.session() as session:
        counts = write_batch(session, payloads, rows, "dev")
    return driver, counts


def bumps(driver):
    return [params for tx in driver.committed for query, params in tx if query == revision.BUMP_REVISION]


N, E = (BASE_NODES, BASE_EDGES)


@pytest.mark.parametrize("scenario, before, after", [
    ("node created", ([], []), (N, [])),
    ("node updated", (N, E), ([node("e1", "Statute", confidence=0.99), N[1]], E)),
    ("node deleted (an orphan entity removed)", (N, E), (N[1:], [])),
    ("relationship created", (N, []), (N, E)),
    ("relationship deleted", (N, E), (N, [])),
    ("relationship replaced by a different one", (N, E), (N, [edge("CITED_BY", "e1", "c1")])),
])
def test_a_batch_that_changes_the_graph_moves_the_revision_once_inside_its_transaction(scenario, before, after):
    payloads, rows = build()
    driver, counts = write(payloads, rows, before, after)
    assert counts["graph_changed"] == 1, scenario
    assert len(bumps(driver)) == 1 and len(driver.committed) == 1 and driver.rolled_back == []
    queries = [q for q, _ in driver.committed[0]]
    assert queries.index(writer.DELETE_ORPHANS) < queries.index(revision.BUMP_REVISION) < queries.index(writer.VERIFY_COUNTS)  # bumped before verification...
    assert queries[-3:] == [writer.VERIFY_COUNTS, writer.VERIFY_EDGE_ACCESS, writer.VERIFY_ENTITY_CLEAN]  # ...which still has the last word


def test_the_bump_carries_only_parameters():
    payloads, rows = build()
    driver, _ = write(payloads, rows, ([], []), (N, E))
    assert bumps(driver) == [{"id": "revision:dev", "kg_env": "dev", "now": NOW}]
    assert "dev" not in revision.BUMP_REVISION and "$id" in revision.BUMP_REVISION and "$now" in revision.BUMP_REVISION


@pytest.mark.parametrize("state", [([], []), (N, E)])
def test_a_batch_that_writes_the_same_data_does_not_move_the_revision(state):
    payloads, rows = build()
    driver, counts = write(payloads, rows, state, state)
    assert "graph_changed" not in counts and bumps(driver) == []
    assert len(driver.committed) == 1  # the batch itself was written (idempotently)


def test_a_rewrite_that_only_changes_timestamps_or_the_extractor_version_is_not_a_change():
    payloads, rows = build()
    later = ([node("e1", "Statute", created_at="t9", updated_at="t9", extraction_version="v9"), N[1]], [edge("MENTIONED_IN", "e1", "c1", created_at="t9")])
    driver, counts = write(payloads, rows, (N, E), later)
    assert "graph_changed" not in counts and bumps(driver) == []


@pytest.mark.parametrize("kwargs, code", [({"chunks": 1}, "VERIFY_COUNTS_MISMATCH"), ({"missing": 2}, "VERIFY_EDGE_ACCESS_MISSING"),
                                          ({"leaked": 1}, "VERIFY_ENTITY_HAS_ACCESS")])
def test_a_batch_that_fails_verification_rolls_back_with_its_bump_so_the_revision_never_moves(kwargs, code):
    payloads, rows = build()
    driver = FakeDriver(scripted(payloads, ([], []), (N, E), **kwargs))
    with pytest.raises(IngestError) as refused:
        with driver.session() as session:
            write_batch(session, payloads, rows, "dev")
    assert refused.value.code == code and driver.committed == []
    assert any(q == revision.BUMP_REVISION for q, _ in driver.rolled_back[0])  # it was issued, inside the transaction that was discarded


def test_a_database_error_during_the_write_leaves_no_bump_behind():
    payloads, rows = build()
    inner = scripted(payloads, ([], []), (N, E))

    def respond(query, params):
        if query == writer.DELETE_ORPHANS:
            raise ConnectionError("neo4j went away")
        return inner(query, params)
    driver = FakeDriver(respond)
    with pytest.raises(ConnectionError):
        with driver.session() as session:
            write_batch(session, payloads, rows, "dev")
    assert driver.committed == [] and not any(q == revision.BUMP_REVISION for q, _ in driver.rolled_back[0])


def test_the_state_read_covers_every_node_and_edge_the_batch_can_touch():
    payloads, rows = build()
    driver, _ = write(payloads, rows, ([], []), (N, E))
    nodes_params = [p for q, p in driver.committed[0] if q == revision.TOUCHED_NODES]
    edge_params = [p for q, p in driver.committed[0] if q == revision.TOUCHED_EDGES]
    assert len(nodes_params) == len(edge_params) == 2  # once before, once after
    assert nodes_params[0] == nodes_params[1] and edge_params[0] == edge_params[1]
    ids = set(nodes_params[0]["node_ids"])
    assert {p.chunk_node_id for p in payloads} <= ids and {p.document_node_id for p in payloads} <= ids and {e for p in payloads for e in p.entity_ids} <= ids
    assert edge_params[0]["chunk_ids"] == [p.chunk_id for p in payloads] and nodes_params[0]["kg_env"] == "dev"


# ---- the ingestion run and the cache hook -----------------------------------------------------------------------------------------------

def payloads_and_resolver(chunk_ids=(1, 2), documents=(7, 7)):
    resolver = Resolver("dev")
    access = lambda document: KgAccess.build(document, "clients/raja", ["WP 12/2024"])
    built = []
    for chunk_id, document in zip(chunk_ids, documents):
        text, reply, language = (EN_TEXT, reply_en(), "en") if chunk_id % 2 else (TA_TEXT, reply_ta(), "ta")
        built.append(build_chunk_payload(chunk_id, document, "h" * 64, language, access(document), validate(reply, text), resolver, "scripted/test", NOW))
    return built, resolver


def ingest(payloads, resolver, before, after, hook, monkeypatch, **verify):
    monkeypatch.setattr("app.kg.ingest.cache_hooks.graph_changed", hook)
    driver = FakeDriver(scripted(payloads, before, after, **verify))
    ingestor = Ingestor(None, SimpleNamespace(version="scripted/test"), driver=driver)
    report = IngestReport("write", "dev", "scripted/test", len(payloads))
    ingestor._write(report, payloads, resolver, "dev", NOW)
    return report, driver


def test_a_committed_batch_that_changed_the_graph_tells_the_cache_which_documents(monkeypatch):
    payloads, resolver = payloads_and_resolver((1, 2, 3), (7, 7, 9))
    calls = []
    report, _ = ingest(payloads, resolver, ([], []), (N, E), calls.append, monkeypatch)
    assert calls == [[7, 9]] and report.errors == [] and report.written["graph_changed"] == 1
    assert report.batches[0]["status"] == "committed" and report.batches[0]["graph_changed"] == 1


def test_a_batch_that_changed_nothing_does_not_touch_the_cache(monkeypatch):
    payloads, resolver = payloads_and_resolver()
    calls = []
    report, _ = ingest(payloads, resolver, (N, E), (N, E), calls.append, monkeypatch)
    assert calls == [] and "graph_changed" not in report.written and report.batches[0]["status"] == "committed"


def test_a_failed_batch_is_not_reported_as_a_graph_change(monkeypatch):
    payloads, resolver = payloads_and_resolver()
    calls = []
    report, driver = ingest(payloads, resolver, ([], []), (N, E), calls.append, monkeypatch, chunks=1)  # verification fails after the bump was issued
    assert calls == [] and report.errors == ["VERIFY_COUNTS_MISMATCH"] and report.batches[0]["status"] == "failed"
    assert "graph_changed" not in report.written and driver.committed == []


def test_a_cache_failure_never_fails_the_graph_write(monkeypatch):
    payloads, resolver = payloads_and_resolver()

    def failing_lifecycle(*args, **kwargs):
        raise ConnectionError("redis down")
    monkeypatch.setattr("app.rag.cache.lifecycle.graph_changed", failing_lifecycle)
    driver = FakeDriver(scripted(payloads, ([], []), (N, E)))  # the real cache_hooks.graph_changed runs and swallows the error
    ingestor = Ingestor(None, SimpleNamespace(version="scripted/test"), driver=driver)
    report = IngestReport("write", "dev", "scripted/test", 2)
    ingestor._write(report, payloads, resolver, "dev", NOW)
    assert report.errors == [] and report.batches[0]["status"] == "committed" and report.written["graph_changed"] == 1
