"""The versioned Neo4j schema of the KG (schema version 1): labels, relationship types, required properties, constraints and indexes.

Pure definitions plus idempotent statement generation (IF NOT EXISTS). Nothing runs against Neo4j until `ensure_schema` is called with a
session, and in Phase A nothing calls it. Cypher cannot take a label or relationship type as a parameter, so every name placed in a
statement comes from the constants below (a closed whitelist plus a strict pattern), never from user or document text.

Model: each extracted thing is an :Entity that also carries one specific label (Statute, Section, Case, ...). :Document and :Chunk are the
provenance anchors; a :Chunk node holds ids and access metadata only, never text (the text stays in PostgreSQL).

Every node and relationship carries kg_env (dev data is kept apart in the one Community database by this property). Access metadata
(app.kg.access) lives on the :Chunk node and on the relationships (the evidence edges), NEVER on :Entity or :Document nodes: a shared
entity (statute, section, case, court) is returned only through an evidence chunk that passes the AccessScope filter.
Community edition has uniqueness constraints and indexes but no existence constraints, so "required property" rules are checked in
Python (`check_properties`) when data is written.
"""
import hashlib
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

SCHEMA_VERSION = 1
META_LABEL = "SchemaMeta"
NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,40}$")

BASE_ENTITY_LABEL = "Entity"
ENTITY_LABELS = ("LegalConcept", "Statute", "Section", "Case", "Court", "Jurisdiction", "Amendment", "Definition", "Party", "Date", "Topic")
ANCHOR_LABELS = ("Document", "Chunk")
NODE_LABELS = (BASE_ENTITY_LABEL,) + ENTITY_LABELS + ANCHOR_LABELS

# relationship type -> allowed (source label, target label) pairs. "Entity" matches any extracted entity.
ALLOWED_RELATIONSHIPS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "MENTIONED_IN": (("Entity", "Chunk"),),
    "DEFINED_BY": (("LegalConcept", "Chunk"),),
    "HAS_SECTION": (("Statute", "Section"),),
    "CITED_BY": (("Section", "Chunk"), ("Case", "Chunk")),
    "INTERPRETS": (("Case", "Statute"),),
    "DECIDED": (("Court", "Case"),),
    "GOVERNS": (("Jurisdiction", "Statute"),),
    "CONTAINS": (("Document", "Chunk"),),
    "AMENDS": (("Amendment", "Statute"),),
    "DEFINED_IN": (("Definition", "Chunk"),),
    "COVERED_BY": (("Topic", "Chunk"),),
    "SUPPORTS": (("Chunk", "Chunk"),),
    "CONFLICTS_WITH": (("Chunk", "Chunk"),),
}
RELATIONSHIP_TYPES = tuple(sorted(ALLOWED_RELATIONSHIPS))

ACCESS_PROPERTIES = ("document_id", "folder_path", "case_numbers", "access_scope", "kg_env")   # always present; workspace_id / tenant_id are optional
OPTIONAL_PROPERTIES = ("workspace_id", "tenant_id")
# Who may see what lives on the CHUNK and on the EDGES that point back to a chunk, never on a shared entity (a statute, a court, a case is
# mentioned by many documents, so it cannot carry one document's permissions). An entity is returned only through an evidence edge/chunk
# that passes the access filter. Entities and documents carry kg_env only.
SHARED_NODE_FORBIDDEN = ("folder_path", "case_numbers", "access_scope", "document_id", "workspace_id", "tenant_id")
REQUIRED_NODE_PROPERTIES = {
    "Entity": ("id", "canonical_name", "name_variants", "language", "created_at", "updated_at", "source_type", "confidence",
               "extraction_version", "status", "provenance_count", "kg_env"),
    "Chunk": ("id", "chunk_id", "content_hash", "language", "created_at", "updated_at", "extraction_version", "status") + ACCESS_PROPERTIES,
    "Document": ("id", "document_id", "created_at", "updated_at", "kg_env"),
}
OPTIONAL_NODE_PROPERTIES = ("effective_from", "effective_to") + OPTIONAL_PROPERTIES
REQUIRED_RELATIONSHIP_PROPERTIES = ("relationship_id", "confidence", "evidence_chunk_id", "evidence_quote", "source_document_id",
                                    "source_chunk_id", "char_start", "char_end", "extraction_version", "created_at", "status") + ACCESS_PROPERTIES
STRUCTURAL_RELATIONSHIPS = ("CONTAINS",)   # made by the code, not extracted from text: no quote or offsets
REQUIRED_STRUCTURAL_PROPERTIES = ("relationship_id", "confidence", "evidence_chunk_id", "source_document_id", "source_chunk_id",
                                  "extraction_version", "created_at", "status") + ACCESS_PROPERTIES
LANGUAGES = ("en", "ta", "mixed")
STATUSES = ("active", "superseded", "draft")

# (constraint name, label, property): uniqueness stops concurrent MERGEs from creating duplicates, so these come before any write.
CONSTRAINTS: Tuple[Tuple[str, str, str], ...] = (
    ("kg_entity_id", "Entity", "id"),
    ("kg_chunk_id", "Chunk", "id"),
    ("kg_document_id", "Document", "id"),
    ("kg_meta_id", META_LABEL, "id"),
)
# (index name, label, property)
NODE_INDEXES: Tuple[Tuple[str, str, str], ...] = (
    ("kg_entity_workspace", "Entity", "workspace_id"),
    ("kg_entity_tenant", "Entity", "tenant_id"),
    ("kg_entity_name", "Entity", "canonical_name"),
    ("kg_entity_language", "Entity", "language"),
    ("kg_entity_status", "Entity", "status"),
    ("kg_entity_from", "Entity", "effective_from"),
    ("kg_entity_to", "Entity", "effective_to"),
    ("kg_entity_env", "Entity", "kg_env"),
    ("kg_chunk_document", "Chunk", "document_id"),
    ("kg_chunk_folder", "Chunk", "folder_path"),
    ("kg_chunk_env", "Chunk", "kg_env"),
    ("kg_chunk_status", "Chunk", "status"),
    ("kg_document_env", "Document", "kg_env"),
)
RELATIONSHIP_INDEX_PROPERTIES = ("document_id", "kg_env", "status")


def check_name(name: str, allowed: Iterable[str]) -> str:
    """A label or relationship type may only be one of the whitelisted names (and match the strict pattern)."""
    if name not in set(allowed) or not NAME_PATTERN.match(name):
        raise ValueError("name is not part of the KG schema")
    return name


class SchemaViolation(ValueError):
    """Properties that break the schema's rules. `code` is an ERROR_CODE (never data)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def check_properties(kind: str, properties: Mapping[str, Any], relationship: Optional[str] = None) -> None:
    """Python-side stand-in for the existence constraints Community edition lacks. kind: Entity, Chunk, Document or Relationship.
    Entities and documents must carry NO access metadata (it belongs on the chunk and on the evidence edges); everything required must be present."""
    if kind == "Relationship":
        required = REQUIRED_STRUCTURAL_PROPERTIES if relationship in STRUCTURAL_RELATIONSHIPS else REQUIRED_RELATIONSHIP_PROPERTIES
    elif kind in REQUIRED_NODE_PROPERTIES:
        required = REQUIRED_NODE_PROPERTIES[kind]
    else:
        raise SchemaViolation("SCHEMA_KIND_UNKNOWN")
    if kind in ("Entity", "Document") and any(name in properties for name in SHARED_NODE_FORBIDDEN if not (kind == "Document" and name == "document_id")):
        raise SchemaViolation("SHARED_NODE_HAS_ACCESS")
    if any(properties.get(name) is None for name in required):
        raise SchemaViolation("SCHEMA_PROPERTY_MISSING")
    if "language" in properties and properties["language"] not in LANGUAGES:
        raise SchemaViolation("SCHEMA_LANGUAGE_INVALID")
    if "status" in properties and properties["status"] not in STATUSES:
        raise SchemaViolation("SCHEMA_STATUS_INVALID")
    confidence = properties.get("confidence")
    if confidence is not None and (isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1):
        raise SchemaViolation("SCHEMA_CONFIDENCE_INVALID")


def relationship_allowed(relationship: str, source_labels: Iterable[str], target_labels: Iterable[str]) -> bool:
    """True when the schema permits this relationship type between nodes that carry these labels."""
    pairs = ALLOWED_RELATIONSHIPS.get(relationship)
    if pairs is None:
        return False
    source_labels, target_labels = set(source_labels), set(target_labels)
    return any(source in source_labels and target in target_labels for source, target in pairs)


def statements() -> List[str]:
    """Every schema statement, in the order they should run (constraints first). Idempotent: safe to run again."""
    labels = set(NODE_LABELS) | {META_LABEL}
    out: List[str] = []
    for name, label, prop in CONSTRAINTS:
        out.append(f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR (n:{check_name(label, labels)}) REQUIRE n.{check_name(prop, [prop])} IS UNIQUE")
    for name, label, prop in NODE_INDEXES:
        out.append(f"CREATE INDEX {name} IF NOT EXISTS FOR (n:{check_name(label, labels)}) ON (n.{check_name(prop, [prop])})")
    for relationship in RELATIONSHIP_TYPES:
        check_name(relationship, RELATIONSHIP_TYPES)
        for prop in RELATIONSHIP_INDEX_PROPERTIES:
            out.append(f"CREATE INDEX kg_rel_{relationship.lower()}_{prop} IF NOT EXISTS FOR ()-[r:{relationship}]-() ON (r.{prop})")
    return out


def schema_fingerprint() -> str:
    """A short digest of the schema statements: it changes whenever the schema changes, so a stored fingerprint shows drift."""
    joined = "\n".join(statements()) + f"\nversion={SCHEMA_VERSION}"
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def ensure_schema(session) -> int:
    """Run every statement; returns how many were issued. Each is its own auto-commit statement (schema changes cannot share a write)."""
    issued = 0
    for statement in statements():
        session.run(statement).consume()
        issued += 1
    return issued


RECORD_VERSION_CYPHER = (f"MERGE (m:{META_LABEL} {{id: 'kg'}}) "
                         "SET m.schema_version = $version, m.fingerprint = $fingerprint, m.kg_env = $kg_env, m.updated_at = $now")


def record_version(session, kg_env: str, now: str) -> None:
    """Stamp the schema version on the graph (parameters only), so a later run can tell which schema the data was written under."""
    session.run(RECORD_VERSION_CYPHER, version=SCHEMA_VERSION, fingerprint=schema_fingerprint(), kg_env=kg_env, now=now).consume()
