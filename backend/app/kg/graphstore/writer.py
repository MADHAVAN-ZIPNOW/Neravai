"""Writing a batch of chunk payloads to Neo4j: idempotent, atomic, parameterized, verified before it commits.

One managed transaction per batch (the driver retries transient failures such as deadlocks, for up to NEO4J_TX_RETRY_SECONDS):
  1. remember which entities these chunks were linked to, then delete the chunks' old evidence edges (so a re-run REPLACES, never duplicates);
  2. MERGE the document and chunk nodes, the entities (variants are unioned, confidence only rises) and the edges, all by deterministic id;
  3. refresh provenance_count and delete entities left without any edge; if the touched part of the graph now differs from what it was before
     step 1 (a fingerprint, graphstore/revision.py), the graph revision moves by one, in this same transaction (counts["graph_changed"] = 1);
  4. read back, still inside the transaction: the chunks and edges of the batch must all be there, every edge must carry its access metadata
     and no entity may carry any. A mismatch raises, the transaction rolls back and nothing is left half written.
Labels and relationship types come from the schema whitelist (Cypher cannot parameterize them); every value is a parameter."""
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from app.kg.graphstore import revision, schema
from app.kg.payload import ChunkPayload, Edge

MAX_BATCH_CHUNKS = 5
NODE_KINDS = {"Entity", "Document", "Chunk"}

PRIOR_ENTITIES = ("MATCH (e:Entity)-[r]-() WHERE r.evidence_chunk_id IN $chunk_ids AND r.kg_env = $kg_env "
                  "RETURN DISTINCT e.id AS id")
DELETE_STALE_EDGES = "MATCH ()-[r]->() WHERE r.evidence_chunk_id IN $chunk_ids AND r.kg_env = $kg_env DELETE r"
MERGE_DOCUMENTS = ("UNWIND $rows AS row MERGE (d:Document {id: row.id}) "
                   "ON CREATE SET d.created_at = row.created_at SET d += row.update")
MERGE_CHUNKS = ("UNWIND $rows AS row MERGE (c:Chunk {id: row.id}) "
                "ON CREATE SET c.created_at = row.created_at SET c += row.update")
REFRESH_PROVENANCE = ("MATCH (e:Entity) WHERE e.id IN $ids "
                      "SET e.provenance_count = size([(e)-[m:MENTIONED_IN]->(:Chunk) | m.relationship_id])")
DELETE_ORPHANS = "MATCH (e:Entity) WHERE e.id IN $ids AND e.kg_env = $kg_env AND NOT EXISTS { (e)--() } DETACH DELETE e"
VERIFY_COUNTS = ("MATCH (c:Chunk) WHERE c.id IN $chunk_node_ids AND c.kg_env = $kg_env WITH count(c) AS chunks "
                 "OPTIONAL MATCH ()-[r]->() WHERE r.evidence_chunk_id IN $chunk_ids AND r.kg_env = $kg_env "
                 "RETURN chunks, count(r) AS edges")
VERIFY_EDGE_ACCESS = ("MATCH ()-[r]->() WHERE r.evidence_chunk_id IN $chunk_ids AND r.kg_env = $kg_env AND "
                      "(r.document_id IS NULL OR r.folder_path IS NULL OR r.case_numbers IS NULL OR r.access_scope IS NULL) "
                      "RETURN count(r) AS missing")
VERIFY_ENTITY_CLEAN = ("MATCH (e:Entity) WHERE e.id IN $ids AND "
                       "(e.folder_path IS NOT NULL OR e.case_numbers IS NOT NULL OR e.access_scope IS NOT NULL OR e.document_id IS NOT NULL) "
                       "RETURN count(e) AS leaked")


class IngestError(Exception):
    """A batch could not be written or did not verify. `code` is an ERROR_CODE (never data)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def entity_statement(label: str) -> str:
    label = schema.check_name(label, schema.ENTITY_LABELS)
    return ("UNWIND $rows AS row MERGE (e:Entity {id: row.id}) "
            "ON CREATE SET e.created_at = row.created_at, e.name_variants = [], e.confidence = 0.0, e.provenance_count = 0 "
            f"SET e:{label} SET e += row.base, "
            "e.name_variants = reduce(acc = [], v IN coalesce(e.name_variants, []) + row.variants | CASE WHEN v IN acc THEN acc ELSE acc + v END), "
            "e.confidence = CASE WHEN row.confidence > e.confidence THEN row.confidence ELSE e.confidence END")


def edge_statement(rel_type: str, source_kind: str, target_kind: str) -> str:
    rel_type = schema.check_name(rel_type, schema.RELATIONSHIP_TYPES)
    source_kind, target_kind = schema.check_name(source_kind, NODE_KINDS), schema.check_name(target_kind, NODE_KINDS)
    return (f"UNWIND $rows AS row MATCH (a:{source_kind} {{id: row.source_id}}) MATCH (b:{target_kind} {{id: row.target_id}}) "
            f"MERGE (a)-[r:{rel_type} {{relationship_id: row.relationship_id}}]->(b) "
            "ON CREATE SET r.created_at = row.created_at SET r += row.update")


def _split(properties: Dict[str, Any]) -> Tuple[Dict[str, Any], Any]:
    update = {key: value for key, value in properties.items() if key != "created_at"}
    return update, properties["created_at"]


def _node_rows(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = []
    for properties in items:
        update, created = _split(properties)
        rows.append({"id": properties["id"], "update": update, "created_at": created})
    return rows


def _entity_rows(rows: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    by_label: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        props = row["properties"]
        base = {key: value for key, value in props.items() if key not in ("created_at", "name_variants", "confidence", "provenance_count")}
        by_label[row["label"]].append({"id": row["id"], "base": base, "variants": props["name_variants"], "confidence": props["confidence"],
                                       "created_at": props["created_at"]})
    return by_label


def _edge_rows(edges: Iterable[Edge]) -> Dict[Tuple[str, str, str], List[Dict[str, Any]]]:
    grouped: Dict[Tuple[str, str, str], Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for edge in edges:
        update, created = _split(edge.properties)
        grouped[(edge.type, edge.source_kind, edge.target_kind)][edge.properties["relationship_id"]] = {
            "source_id": edge.source_id, "target_id": edge.target_id, "relationship_id": edge.properties["relationship_id"],
            "update": update, "created_at": created}
    return {key: list(rows.values()) for key, rows in grouped.items()}


def _counters(result: Any) -> Any:
    return result.consume().counters


def write_batch(session: Any, payloads: Sequence[ChunkPayload], entity_rows: Sequence[Dict[str, Any]], kg_env: str) -> Dict[str, int]:
    """Write one batch atomically and return counts. Raises IngestError (and rolls back) if the batch does not verify."""
    if not payloads:
        return {}
    if len(payloads) > MAX_BATCH_CHUNKS:
        raise IngestError("BATCH_TOO_LARGE")
    for payload in payloads:
        if payload.chunk_properties.get("kg_env") != kg_env or any(e.properties.get("kg_env") != kg_env for e in payload.edges):
            raise IngestError("ENVIRONMENT_MISMATCH")
    chunk_ids = [p.chunk_id for p in payloads]
    chunk_node_ids = [p.chunk_node_id for p in payloads]
    entity_ids = sorted({e for p in payloads for e in p.entity_ids})
    edge_groups = _edge_rows(edge for p in payloads for edge in p.edges)
    expected_edges = sum(len(rows) for rows in edge_groups.values())
    documents = {p.document_node_id: p.document_properties for p in payloads}

    def work(tx: Any) -> Dict[str, int]:
        counts: Counter = Counter()
        prior = {row["id"] for row in tx.run(PRIOR_ENTITIES, chunk_ids=chunk_ids, kg_env=kg_env)}
        node_ids = sorted({*chunk_node_ids, *documents, *prior, *entity_ids})   # everything this batch can create, change or delete
        before = revision.touched_state(tx, node_ids, chunk_ids, kg_env)
        counts["edges_replaced"] = getattr(_counters(tx.run(DELETE_STALE_EDGES, chunk_ids=chunk_ids, kg_env=kg_env)), "relationships_deleted", 0)
        tx.run(MERGE_DOCUMENTS, rows=_node_rows(documents.values())).consume()
        counts["chunk_nodes_created"] = getattr(_counters(tx.run(MERGE_CHUNKS, rows=_node_rows(p.chunk_properties for p in payloads))), "nodes_created", 0)
        for label, rows in sorted(_entity_rows(entity_rows).items()):
            counts["entity_nodes_created"] += getattr(_counters(tx.run(entity_statement(label), rows=rows)), "nodes_created", 0)
        for (rel_type, source_kind, target_kind), rows in sorted(edge_groups.items()):
            counts["edges_created"] += getattr(_counters(tx.run(edge_statement(rel_type, source_kind, target_kind), rows=rows)), "relationships_created", 0)
        touched = sorted(prior | set(entity_ids))
        tx.run(REFRESH_PROVENANCE, ids=touched).consume()
        counts["orphan_entities_deleted"] = getattr(_counters(tx.run(DELETE_ORPHANS, ids=touched, kg_env=kg_env)), "nodes_deleted", 0)
        if revision.touched_state(tx, node_ids, chunk_ids, kg_env) != before:   # the graph really changed: move the revision, in THIS transaction,
            revision.bump(tx, kg_env, payloads[0].chunk_properties["updated_at"])   # so a batch that fails verification below never moves it
            counts["graph_changed"] = 1
        found = tx.run(VERIFY_COUNTS, chunk_node_ids=chunk_node_ids, chunk_ids=chunk_ids, kg_env=kg_env).single()
        if not found or found["chunks"] != len(payloads) or found["edges"] != expected_edges:
            raise IngestError("VERIFY_COUNTS_MISMATCH")
        missing = tx.run(VERIFY_EDGE_ACCESS, chunk_ids=chunk_ids, kg_env=kg_env).single()
        if not missing or missing["missing"] != 0:
            raise IngestError("VERIFY_EDGE_ACCESS_MISSING")
        leaked = tx.run(VERIFY_ENTITY_CLEAN, ids=entity_ids).single() if entity_ids else {"leaked": 0}
        if not leaked or leaked["leaked"] != 0:
            raise IngestError("VERIFY_ENTITY_HAS_ACCESS")
        counts["entities_in_batch"], counts["edges_in_batch"] = len(entity_ids), expected_edges
        return dict(counts)

    return session.execute_write(work)
