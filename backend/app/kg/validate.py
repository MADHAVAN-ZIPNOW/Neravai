"""Validation of what the model returned, against the chunk text. The model proposes; this module decides.

Nothing is kept unless the text supports it:
- an entity's name must appear in the (masked) chunk text; its character span is found HERE, never trusted from the model;
- a relationship's quote must appear in the chunk text, must contain the names of both ends, and its offsets are found here;
- types and endpoints must be allowed by the schema; identifiers (PII) and over-long or malformed items are dropped.
Evidence text is always taken from the MASKED chunk, so an identifier cannot reach the graph through a quote.
Rejections are counted by CODE only (never text), so the report and the logs can show them safely."""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from app.kg import extraction_schema as contract
from app.kg.graphstore import schema
from app.kg.language import detect_language
from app.kg.privacy import has_pii

SPACE = re.compile(r"\s+")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@dataclass(frozen=True)
class VEntity:
    local_id: str
    label: str
    surface: str          # as written in the (masked) chunk
    char_start: int
    char_end: int
    confidence: float
    uncertain: bool
    language: str


@dataclass(frozen=True)
class VRelationship:
    type: str
    source: str           # local id of an entity
    target: Optional[str]  # local id of an entity, or None when the target is the chunk itself
    quote: str
    char_start: int
    char_end: int
    confidence: float
    uncertain: bool


@dataclass
class ValidatedExtraction:
    entities: List[VEntity] = field(default_factory=list)
    relationships: List[VRelationship] = field(default_factory=list)
    rejected: Counter = field(default_factory=Counter)


def locate(text: str, needle: str) -> Optional[Tuple[int, int]]:
    """(start, end) of `needle` in `text`: exact, then case-insensitive (same length only), then ignoring differences in whitespace."""
    if not needle or not needle.strip():
        return None
    index = text.find(needle)
    if index != -1:
        return index, index + len(needle)
    lowered, needle_lowered = text.lower(), needle.lower()
    if len(lowered) == len(text):
        index = lowered.find(needle_lowered)
        if index != -1:
            return index, index + len(needle)
    pieces: List[str] = []
    mapping: List[int] = []
    previous_space = False
    for position, char in enumerate(text):
        if char.isspace():
            if not previous_space:
                pieces.append(" ")
                mapping.append(position)
            previous_space = True
        else:
            pieces.append(char.lower())
            mapping.append(position)
            previous_space = False
    squeezed = SPACE.sub(" ", needle.strip()).lower()
    index = "".join(pieces).find(squeezed)
    if index == -1:
        return None
    start, end = mapping[index], mapping[index + len(squeezed) - 1] + 1
    return start, end


def _clean(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = CONTROL.sub("", unicodedata.normalize("NFC", value))
    return SPACE.sub(" ", text).strip() or None


def _confidence(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not 0.0 <= float(value) <= 1.0:
        return None
    return round(float(value), 3)


def validate(raw: Any, masked_text: str) -> ValidatedExtraction:
    """Check the model's reply against the masked chunk text and return only what the text supports."""
    result = ValidatedExtraction()
    reject = result.rejected
    if not isinstance(raw, Mapping) or not isinstance(raw.get("entities"), list) or not isinstance(raw.get("relationships"), list):
        reject["REPLY_MALFORMED"] += 1
        return result
    if len(raw["entities"]) > contract.MAX_ENTITIES:
        reject["TOO_MANY_ENTITIES"] += len(raw["entities"]) - contract.MAX_ENTITIES
    if len(raw["relationships"]) > contract.MAX_RELATIONSHIPS:
        reject["TOO_MANY_RELATIONSHIPS"] += len(raw["relationships"]) - contract.MAX_RELATIONSHIPS

    by_id: Dict[str, VEntity] = {}
    for item in raw["entities"][: contract.MAX_ENTITIES]:
        if not isinstance(item, Mapping):
            reject["ENTITY_MALFORMED"] += 1
            continue
        local_id, label, name = _clean(item.get("id")), item.get("type"), _clean(item.get("name"))
        confidence = _confidence(item.get("confidence"))
        if not local_id or name is None or confidence is None or not isinstance(item.get("uncertain"), bool):
            reject["ENTITY_MALFORMED"] += 1
            continue
        if label not in contract.ENTITY_TYPES:
            reject["ENTITY_TYPE_NOT_ALLOWED"] += 1
            continue
        if local_id in by_id:
            reject["ENTITY_DUPLICATE_ID"] += 1
            continue
        if len(name) < 2 or len(name) > contract.MAX_NAME_CHARS:
            reject["ENTITY_NAME_LENGTH"] += 1
            continue
        if has_pii(name):
            reject["ENTITY_PII"] += 1
            continue
        span = locate(masked_text, name)
        if span is None:
            reject["ENTITY_NOT_IN_TEXT"] += 1
            continue
        if confidence < contract.MIN_CONFIDENCE:
            reject["ENTITY_LOW_CONFIDENCE"] += 1
            continue
        surface = SPACE.sub(" ", masked_text[span[0]:span[1]]).strip()
        if has_pii(surface):
            reject["ENTITY_PII"] += 1
            continue
        entity = VEntity(local_id, label, surface, span[0], span[1], confidence,
                         bool(item["uncertain"]) or confidence < contract.UNCERTAIN_BELOW, detect_language(surface))
        by_id[local_id] = entity
        result.entities.append(entity)

    seen = set()
    for item in raw["relationships"][: contract.MAX_RELATIONSHIPS]:
        if not isinstance(item, Mapping):
            reject["RELATIONSHIP_MALFORMED"] += 1
            continue
        rel_type, source_id, target_id = item.get("type"), _clean(item.get("source")), _clean(item.get("target"))
        quote, confidence = _clean(item.get("quote")), _confidence(item.get("confidence"))
        if not source_id or not target_id or quote is None or confidence is None or not isinstance(item.get("uncertain"), bool):
            reject["RELATIONSHIP_MALFORMED"] += 1
            continue
        target_kind = contract.EXTRACTABLE_RELATIONSHIPS.get(rel_type) if isinstance(rel_type, str) else None
        if target_kind is None:
            reject["RELATIONSHIP_TYPE_NOT_ALLOWED"] += 1
            continue
        source = by_id.get(source_id)
        target = by_id.get(target_id) if target_kind == "entity" else None
        if source is None or (target_kind == "entity" and target is None) or (target_kind == "chunk" and target_id.upper() != "CHUNK"):
            reject["RELATIONSHIP_ENDPOINT_UNKNOWN"] += 1
            continue
        target_labels = {"Entity", target.label} if target else {"Chunk"}
        if not schema.relationship_allowed(rel_type, {"Entity", source.label}, target_labels):
            reject["RELATIONSHIP_ENDPOINT_TYPE"] += 1
            continue
        if len(quote) > contract.MAX_QUOTE_CHARS:
            reject["QUOTE_TOO_LONG"] += 1
            continue
        span = locate(masked_text, quote)
        if span is None:
            reject["QUOTE_NOT_IN_TEXT"] += 1
            continue
        evidence = masked_text[span[0]:span[1]]
        if locate(evidence, source.surface) is None or (target is not None and locate(evidence, target.surface) is None):
            reject["QUOTE_MISSING_ENDPOINT"] += 1
            continue
        if confidence < contract.MIN_CONFIDENCE:
            reject["RELATIONSHIP_LOW_CONFIDENCE"] += 1
            continue
        key = (rel_type, source.local_id, target.local_id if target else None, span)
        if key in seen:
            reject["RELATIONSHIP_DUPLICATE"] += 1
            continue
        seen.add(key)
        result.relationships.append(VRelationship(rel_type, source.local_id, target.local_id if target else None, SPACE.sub(" ", evidence).strip(),
                                                  span[0], span[1], confidence, bool(item["uncertain"]) or confidence < contract.UNCERTAIN_BELOW))
    return result
