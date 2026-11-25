"""Read-only validation of the graph against the source chunks. Nothing here writes, anywhere.

Checks (each returns a COUNT of violations; the graph is valid only when every count is 0):
  entities_without_evidence      an entity with no MENTIONED_IN edge to a chunk                       (no graph-only entities)
  relationships_without_evidence an extracted edge without quote, offsets or evidence chunk           (no graph-only facts)
  orphan_entities                an entity with no edge at all
  entities_with_access_data      access metadata found on a shared entity or a document node          (must live on chunks and edges only)
  edges_missing_access           an edge without document_id / folder_path / case_numbers / access_scope
  chunks_not_live                a chunk node whose chunk is not live in PostgreSQL (version or tag), or no longer exists
  chunks_hash_mismatch           the chunk text changed since the extraction (content hash differs)
  chunks_access_mismatch         folder / case numbers on the chunk node differ from the chunk's own metadata
  quotes_not_in_source           an evidence quote that is not found at its offsets in the (masked) source text
  confidence_out_of_range        confidence outside 0.5..1
  wrong_environment              a node or edge without this environment's kg_env
Plus counts: chunks, entities, relationships, entities per chunk, language coverage."""
import re
from typing import Any, Dict, List, Optional

from app.kg import settings as kg_settings
from app.kg.access import KgAccess, KgAccessError
from app.kg.graphstore import driver as graph_driver
from app.kg.graphstore import schema
from app.kg.privacy import mask_text
from app.kg.search import verify_live_chunks
from app.search.access import UNRESTRICTED

SPACE = re.compile(r"\s+")
EXTRACTED = tuple(t for t in schema.RELATIONSHIP_TYPES if t not in schema.STRUCTURAL_RELATIONSHIPS)

QUERIES = {
    "entities_without_evidence": "MATCH (e:Entity) WHERE e.kg_env = $env AND NOT EXISTS { (e)-[:MENTIONED_IN]->(:Chunk) } RETURN count(e) AS n",
    "relationships_without_evidence": ("MATCH ()-[r]->() WHERE r.kg_env = $env AND type(r) <> 'CONTAINS' AND (r.evidence_quote IS NULL OR r.char_start IS NULL "
                                       "OR r.char_end IS NULL OR r.evidence_chunk_id IS NULL) RETURN count(r) AS n"),
    "orphan_entities": "MATCH (e:Entity) WHERE e.kg_env = $env AND NOT EXISTS { (e)--() } RETURN count(e) AS n",
    "entities_with_access_data": ("MATCH (n) WHERE n.kg_env = $env AND (n:Entity OR n:Document) AND (n.folder_path IS NOT NULL OR n.case_numbers IS NOT NULL "
                                  "OR n.access_scope IS NOT NULL) RETURN count(n) AS n"),
    "edges_missing_access": ("MATCH ()-[r]->() WHERE r.kg_env = $env AND (r.document_id IS NULL OR r.folder_path IS NULL OR r.case_numbers IS NULL "
                             "OR r.access_scope IS NULL) RETURN count(r) AS n"),
    "confidence_out_of_range": ("MATCH ()-[r]->() WHERE r.kg_env = $env AND type(r) <> 'CONTAINS' AND (r.confidence < 0.5 OR r.confidence > 1.0) RETURN count(r) AS n"),
    "wrong_environment": "MATCH (n) WHERE NOT n:SchemaMeta AND (n.kg_env IS NULL OR n.kg_env <> $env) RETURN count(n) AS n",
}


def verify_graph(conn: Any, kg_env: Optional[str] = None, driver: Any = None) -> Dict[str, Any]:
    env = kg_env or kg_settings.load().kg_env
    report: Dict[str, Any] = {"kg_env": env, "violations": {}, "counts": {}}
    with graph_driver.session(driver) as session:
        for name, text in QUERIES.items():
            report["violations"][name] = session.run(text, {"env": env}).single()["n"]
        chunks = [dict(r) for r in session.run("MATCH (c:Chunk) WHERE c.kg_env = $env RETURN c.chunk_id AS chunk_id, c.content_hash AS content_hash, "
                                               "c.folder_path AS folder_path, c.case_numbers AS case_numbers, c.language AS language", {"env": env})]
        edges = [dict(r) for r in session.run("MATCH ()-[r]->() WHERE r.kg_env = $env AND type(r) <> 'CONTAINS' RETURN r.evidence_chunk_id AS chunk_id, "
                                              "r.char_start AS s, r.char_end AS e, r.evidence_quote AS quote, type(r) AS type", {"env": env})]
        counts = session.run("MATCH (e:Entity) WHERE e.kg_env = $env WITH count(e) AS entities MATCH ()-[r]->() WHERE r.kg_env = $env AND type(r) IN $types "
                             "RETURN entities, count(r) AS relationships", {"env": env, "types": list(EXTRACTED)}).single()
    live = verify_live_chunks(conn, [c["chunk_id"] for c in chunks], UNRESTRICTED)
    rows = {r["chunk_id"]: r for r in conn.execute("SELECT id AS chunk_id, content, metadata FROM document_chunks WHERE id = ANY(%(ids)s)",
                                                   {"ids": [c["chunk_id"] for c in chunks] or [0]}).fetchall()}
    not_live = hash_bad = access_bad = 0
    for chunk in chunks:
        info = live.get(chunk["chunk_id"])
        if info is None:
            not_live += 1
            continue
        if info["content_hash"] != (chunk["content_hash"] or "").strip():
            hash_bad += 1
        row = rows.get(chunk["chunk_id"])
        try:
            expected = KgAccess.from_chunk(info["document_id"], row["metadata"] if row else None)
            if expected.folder_path != chunk["folder_path"] or list(expected.case_numbers) != list(chunk["case_numbers"] or []):
                access_bad += 1
        except KgAccessError:
            access_bad += 1
    quotes_bad = 0
    masked_cache: Dict[int, str] = {}
    for edge in edges:
        row = rows.get(edge["chunk_id"])
        if row is None or edge["s"] is None or edge["e"] is None:
            quotes_bad += 1
            continue
        masked = masked_cache.setdefault(edge["chunk_id"], mask_text(row["content"])[0])
        if SPACE.sub(" ", masked[edge["s"]:edge["e"]]).strip() != SPACE.sub(" ", edge["quote"] or "").strip():
            quotes_bad += 1
    report["violations"].update(chunks_not_live=not_live, chunks_hash_mismatch=hash_bad, chunks_access_mismatch=access_bad, quotes_not_in_source=quotes_bad)
    languages: Dict[str, int] = {}
    for chunk in chunks:
        languages[chunk["language"]] = languages.get(chunk["language"], 0) + 1
    report["counts"] = {"chunks": len(chunks), "entities": counts["entities"] if counts else 0, "relationships": counts["relationships"] if counts else 0,
                        "chunk_languages": languages, "evidence_edges_checked": len(edges)}
    report["ok"] = all(v == 0 for v in report["violations"].values()) and len(chunks) > 0
    return report
