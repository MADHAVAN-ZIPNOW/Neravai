"""From a validated extraction to the rows written to Neo4j. Pure functions, no database.

Where access lives (the rule for shared entities): the :Chunk node and EVERY edge carry the chunk's access metadata (document_id, folder_path,
case_numbers, access_scope, kg_env, optional workspace_id/tenant_id). :Entity and :Document nodes carry none: a statute or a court is mentioned
by many documents and must be reachable only through an evidence edge whose chunk the user may see.
Every id is deterministic (environment + content), so writing the same chunk again changes nothing."""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from app.kg.access import KgAccess
from app.kg.graphstore import schema
from app.kg.resolve import Resolver, digest
from app.kg.validate import ValidatedExtraction

STATUS = "active"


@dataclass(frozen=True)
class Edge:
    type: str
    source_kind: str     # Entity | Document
    source_id: str
    target_kind: str     # Entity | Chunk
    target_id: str
    properties: Dict[str, Any]


@dataclass
class ChunkPayload:
    chunk_id: int
    document_id: int
    chunk_node_id: str
    document_node_id: str
    chunk_properties: Dict[str, Any]
    document_properties: Dict[str, Any]
    edges: List[Edge] = field(default_factory=list)
    entity_ids: Set[str] = field(default_factory=set)


def chunk_node_id(kg_env: str, chunk_id: int) -> str:
    return f"{kg_env}:c:{chunk_id}"


def document_node_id(kg_env: str, document_id: int) -> str:
    return f"{kg_env}:d:{document_id}"


def relationship_id(kg_env: str, rel_type: str, source_id: str, target_id: str, chunk_id: int, start: Optional[int], end: Optional[int]) -> str:
    return f"{kg_env}:r:{digest(rel_type, source_id, target_id, chunk_id, start, end)}"


def build_chunk_payload(chunk_id: int, document_id: int, content_hash: str, chunk_language: str, access: KgAccess, validated: ValidatedExtraction,
                        resolver: Resolver, extractor_version: str, now: str) -> ChunkPayload:
    env = resolver.kg_env
    chunk_nid, doc_nid = chunk_node_id(env, chunk_id), document_node_id(env, document_id)
    access_props = access.to_properties(env)

    chunk_props = {"id": chunk_nid, "chunk_id": chunk_id, "content_hash": content_hash, "language": chunk_language, "created_at": now,
                   "updated_at": now, "extraction_version": extractor_version, "status": STATUS, **access_props}
    doc_props = {"id": doc_nid, "document_id": document_id, "created_at": now, "updated_at": now, "kg_env": env}
    schema.check_properties("Chunk", chunk_props)
    schema.check_properties("Document", doc_props)
    payload = ChunkPayload(chunk_id, document_id, chunk_nid, doc_nid, chunk_props, doc_props)

    def edge_props(rel_type: str, source_id: str, target_id: str, confidence: float, uncertain: bool, quote: Optional[str],
                   start: Optional[int], end: Optional[int]) -> Dict[str, Any]:
        props = {"relationship_id": relationship_id(env, rel_type, source_id, target_id, chunk_id, start, end), "confidence": confidence,
                 "evidence_chunk_id": chunk_id, "source_document_id": document_id, "source_chunk_id": chunk_id,
                 "extraction_version": extractor_version, "created_at": now, "status": STATUS, **access_props}
        if rel_type not in schema.STRUCTURAL_RELATIONSHIPS:
            props.update(evidence_quote=quote, char_start=start, char_end=end, uncertain=uncertain)
        schema.check_properties("Relationship", props, rel_type)
        return props

    payload.edges.append(Edge("CONTAINS", "Document", doc_nid, "Chunk", chunk_nid, edge_props("CONTAINS", doc_nid, chunk_nid, 1.0, False, None, None, None)))

    resolved: Dict[str, str] = {}
    for entity in validated.entities:
        entity_id = resolver.resolve(entity.label, entity.surface, entity.confidence)
        resolved[entity.local_id] = entity_id
        payload.entity_ids.add(entity_id)
        payload.edges.append(Edge("MENTIONED_IN", "Entity", entity_id, "Chunk", chunk_nid,
                                  edge_props("MENTIONED_IN", entity_id, chunk_nid, entity.confidence, entity.uncertain, entity.surface,
                                             entity.char_start, entity.char_end)))
    for relation in validated.relationships:
        source_id = resolved[relation.source]
        if relation.target is None:
            payload.edges.append(Edge(relation.type, "Entity", source_id, "Chunk", chunk_nid,
                                      edge_props(relation.type, source_id, chunk_nid, relation.confidence, relation.uncertain, relation.quote,
                                                 relation.char_start, relation.char_end)))
        else:
            target_id = resolved[relation.target]
            payload.edges.append(Edge(relation.type, "Entity", source_id, "Entity", target_id,
                                      edge_props(relation.type, source_id, target_id, relation.confidence, relation.uncertain, relation.quote,
                                                 relation.char_start, relation.char_end)))
    return payload


def entity_rows(resolver: Resolver, entity_ids: Set[str], extractor_version: str, now: str) -> List[Dict[str, Any]]:
    """The :Entity nodes to write: {id, label, properties}. No access metadata (see the module note)."""
    rows = []
    for entity_id in sorted(entity_ids):
        entity = resolver.entities[entity_id]
        props = {"id": entity.entity_id, "canonical_name": entity.canonical_name, "name_variants": sorted(entity.variants), "language": entity.language,
                 "created_at": now, "updated_at": now, "source_type": "chunk_extraction", "confidence": round(entity.confidence, 3),
                 "extraction_version": extractor_version, "status": STATUS, "provenance_count": 0, "kg_env": resolver.kg_env}
        schema.check_properties("Entity", props)
        rows.append({"id": entity.entity_id, "label": schema.check_name(entity.label, schema.ENTITY_LABELS), "properties": props})
    return rows
