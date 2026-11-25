"""The strict contract for entity/relationship extraction: what Claude may return and the limits checked in code (validate.py).

The model proposes; the code decides. Nothing it returns is stored unless validate.py can find the supporting text in the chunk.
There is deliberately NO person type (privacy: see app/kg/privacy.py) and no chunk-to-chunk relationship (needs cross-chunk comparison; later)."""
from typing import Any, Dict, Tuple

from app.kg.graphstore import schema

SCHEMA_VERSION = 1
PROMPT_VERSION = "p1"
ENTITY_TYPES: Tuple[str, ...] = ("LegalConcept", "Statute", "Section", "Case", "Court", "Jurisdiction", "Amendment", "Definition", "Topic", "Date")
# relationship type -> kind of target: 'entity' (another extracted entity) or 'chunk' (the chunk the text is in)
EXTRACTABLE_RELATIONSHIPS: Dict[str, str] = {
    "HAS_SECTION": "entity", "INTERPRETS": "entity", "DECIDED": "entity", "GOVERNS": "entity", "AMENDS": "entity",
    "DEFINED_BY": "chunk", "DEFINED_IN": "chunk", "CITED_BY": "chunk", "COVERED_BY": "chunk",
}
MAX_ENTITIES = 40
MAX_RELATIONSHIPS = 40
MAX_NAME_CHARS = 160
MAX_QUOTE_CHARS = 300
MIN_CONFIDENCE = 0.5          # below this an item is dropped, not stored
UNCERTAIN_BELOW = 0.7         # below this an item is stored but marked uncertain

assert set(ENTITY_TYPES) <= set(schema.ENTITY_LABELS) and set(EXTRACTABLE_RELATIONSHIPS) <= set(schema.RELATIONSHIP_TYPES)

CLAUDE_OUTPUT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["entities", "relationships"],
    "properties": {
        "entities": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["id", "type", "name", "confidence", "uncertain"],
                "properties": {
                    "id": {"type": "string"},
                    "type": {"type": "string", "enum": list(ENTITY_TYPES)},
                    "name": {"type": "string"},
                    "confidence": {"type": "number"},
                    "uncertain": {"type": "boolean"},
                },
            },
        },
        "relationships": {
            "type": "array",
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["type", "source", "target", "quote", "confidence", "uncertain"],
                "properties": {
                    "type": {"type": "string", "enum": list(EXTRACTABLE_RELATIONSHIPS)},
                    "source": {"type": "string"},
                    "target": {"type": "string"},
                    "quote": {"type": "string"},
                    "confidence": {"type": "number"},
                    "uncertain": {"type": "boolean"},
                },
            },
        },
    },
}
