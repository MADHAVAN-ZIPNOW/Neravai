"""The graph REVISION: a counter that moves exactly when graph data really changes, kept in Neo4j so every API worker and every ingestion process sees the
same number.

Where it lives: one :SchemaMeta node per kg_env (id `revision:<kg_env>`; the label and its uniqueness constraint already exist, so there is no schema
change, and the environment check in verify.py already skips SchemaMeta). A graph that was written before this existed simply has no such node: its
revision reads as 0, and the first real change makes it 1.

When it moves: `writer.write_batch` fingerprints the part of the graph a batch touches (the batch's chunk and document nodes, the entities the chunks were
linked to before or are linked to now, and every evidence edge of those chunks) BEFORE and AFTER writing, inside the same transaction. The revision is
bumped only if the two fingerprints differ, so a re-run that writes the same data changes nothing (no new revision, no cache invalidation). Because the
bump is part of the batch's transaction, a batch that fails verification and rolls back never moves the revision: a failed update is never reported as a
change.

The fingerprint covers what a search can see: node labels and properties, edge types, ends and properties. It ignores only timestamps and the extractor
version (the same facts written again at another time are not a change). Lists are compared as sets of values (the order a Cypher `reduce` happened to
build them in is not a change). Nothing in it is ever logged or returned: only the digest is compared."""
import hashlib
import json
from typing import Any, Dict, Iterable, List, Sequence

from app.kg.graphstore import schema

IGNORED_PROPERTIES = frozenset({"created_at", "updated_at", "extraction_version"})


def revision_id(kg_env: str) -> str:
    return f"revision:{kg_env}"


READ_REVISION = f"MATCH (m:{schema.META_LABEL} {{id: $id}}) RETURN m.revision AS revision"
BUMP_REVISION = (f"MERGE (m:{schema.META_LABEL} {{id: $id}}) ON CREATE SET m.kg_env = $kg_env, m.revision = 0 "
                 "SET m.revision = m.revision + 1, m.updated_at = $now RETURN m.revision AS revision")
TOUCHED_NODES = "MATCH (n) WHERE n.id IN $node_ids AND n.kg_env = $kg_env RETURN n.id AS id, labels(n) AS labels, properties(n) AS props"
TOUCHED_EDGES = ("MATCH (a)-[r]->(b) WHERE r.evidence_chunk_id IN $chunk_ids AND r.kg_env = $kg_env "
                 "RETURN type(r) AS type, a.id AS source, b.id AS target, properties(r) AS props")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in sorted(value.items()) if key not in IGNORED_PROPERTIES}
    if isinstance(value, (list, tuple)):
        return sorted((_clean(item) for item in value), key=_canonical)
    return value


def fingerprint(nodes: Iterable[Dict[str, Any]], edges: Iterable[Dict[str, Any]]) -> str:
    """A digest of the nodes and edges given (as dicts with id/labels/props and type/source/target/props). Order- and timestamp-insensitive."""
    node_part = sorted(_canonical([row["id"], sorted(row["labels"]), _clean(dict(row["props"]))]) for row in nodes)
    edge_part = sorted(_canonical([row["type"], row["source"], row["target"], _clean(dict(row["props"]))]) for row in edges)
    return hashlib.sha256(_canonical([node_part, edge_part]).encode("utf-8")).hexdigest()


def touched_state(tx: Any, node_ids: Sequence[str], chunk_ids: Sequence[int], kg_env: str) -> str:
    """The fingerprint of the touched part of the graph, read inside the batch's own transaction."""
    nodes = [{"id": row["id"], "labels": row["labels"], "props": row["props"]} for row in tx.run(TOUCHED_NODES, node_ids=list(node_ids), kg_env=kg_env)]
    edges = [{"type": row["type"], "source": row["source"], "target": row["target"], "props": row["props"]}
             for row in tx.run(TOUCHED_EDGES, chunk_ids=list(chunk_ids), kg_env=kg_env)]
    return fingerprint(nodes, edges)


def bump(tx: Any, kg_env: str, now: str) -> int:
    """Move the revision by one, inside the batch's transaction. Returns the new revision."""
    row = tx.run(BUMP_REVISION, id=revision_id(kg_env), kg_env=kg_env, now=now).single()
    return int(row["revision"]) if row else 0


def read(session: Any, kg_env: str) -> int:
    """The current revision (0 when the graph has none yet). Raises what the session raises."""
    row = session.run(READ_REVISION, id=revision_id(kg_env)).single()
    return int(row["revision"]) if row and row["revision"] is not None else 0
