"""Entity resolution: the same real-world thing, named differently, becomes one entity; anything risky is flagged, never silently merged.

Order of evidence, strongest first (all deterministic):
  exact       the same label and the same surface form
  normalized  the same label and the same normalized form (case, spacing, punctuation, "Sec."/"u/s", a trailing year on a statute)
  alias       the same label and the same target in the reviewed alias table (this is the ONLY route that joins a Tamil and an English name)
  fuzzy       only for LegalConcept / Topic / Definition, same script, same digits, similarity >= 0.95
Everything else that looks similar (statutes, sections, cases, courts, jurisdictions, amendments; or any name with different digits) is
NOT merged: a similar pair is recorded as a conflict for human review, and the same name under two labels is recorded as a type conflict.

Entity ids are deterministic: the same (environment, label, canonical key) always gives the same id, which is what makes re-ingestion idempotent.
The environment is part of the id so dev data can never share a node with another environment's data in the one Community database."""
import difflib
import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Set

from app.kg import normalize
from app.kg.language import TAMIL_END, TAMIL_START, combine, detect_language


def digest(*parts) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:32]


def entity_id(kg_env: str, label: str, key: str) -> str:
    return f"{kg_env}:e:{digest(label, key)}"


@dataclass
class ResolvedEntity:
    entity_id: str
    label: str
    key: str
    canonical_name: str
    variants: Set[str] = field(default_factory=set)
    languages: Set[str] = field(default_factory=set)
    confidence: float = 0.0
    mentions: int = 0

    @property
    def language(self) -> str:
        return combine(self.languages)


@dataclass(frozen=True)
class Conflict:
    kind: str        # fuzzy_candidate | type_conflict
    label_a: str
    label_b: str
    id_a: str
    id_b: str
    ratio: float


def _script(text: str) -> str:
    return "ta" if any(TAMIL_START <= ord(ch) <= TAMIL_END for ch in text) else "latin"


class Resolver:
    def __init__(self, kg_env: str) -> None:
        self.kg_env = kg_env
        self.entities: Dict[str, ResolvedEntity] = {}
        self.conflicts: List[Conflict] = []
        self.merged: Dict[str, int] = {"exact": 0, "normalized": 0, "alias": 0, "fuzzy": 0}
        self._by_label: Dict[str, Dict[str, ResolvedEntity]] = {}
        self._flagged: Set[frozenset] = set()

    def resolve(self, label: str, surface: str, confidence: float) -> str:
        """Register one mention and return the id of the entity it belongs to."""
        normalized = normalize.normalize_name(surface, label)
        key = normalize.canonical_key(label, surface)
        known = self._by_label.setdefault(label, {})
        entity = known.get(key)
        if entity is not None:
            if surface in entity.variants:
                self.merged["exact"] += 1
            elif key != normalized:
                self.merged["alias"] += 1
            else:
                self.merged["normalized"] += 1
        else:
            entity = self._fuzzy_target(label, key, known)
            if entity is not None:
                self.merged["fuzzy"] += 1
            else:
                entity = ResolvedEntity(entity_id(self.kg_env, label, key), label, key, normalize.display_name(label, key, surface))
                known[key] = entity
                self.entities[entity.entity_id] = entity
                self._flag_similar(label, key, entity)
        entity.variants.add(surface)
        entity.languages.add(detect_language(surface))
        entity.confidence = max(entity.confidence, confidence)
        entity.mentions += 1
        return entity.entity_id

    def _fuzzy_target(self, label: str, key: str, known: Dict[str, ResolvedEntity]):
        if label not in normalize.FUZZY_MERGE_LABELS:
            return None
        for other_key, other in known.items():
            if _script(other_key) == _script(key) and normalize.digits_of(other_key) == normalize.digits_of(key):
                if difflib.SequenceMatcher(None, key, other_key).ratio() >= normalize.FUZZY_MERGE_RATIO:
                    return other
        return None

    def _flag_similar(self, label: str, key: str, entity: ResolvedEntity) -> None:
        """A new entity: record look-alikes for review instead of merging them."""
        for other_label, others in self._by_label.items():
            for other_key, other in others.items():
                if other is entity:
                    continue
                pair = frozenset((entity.entity_id, other.entity_id))
                if pair in self._flagged:
                    continue
                if other_label != label and other_key == key:
                    self._flagged.add(pair)
                    self.conflicts.append(Conflict("type_conflict", label, other_label, entity.entity_id, other.entity_id, 1.0))
                elif (other_label == label and _script(other_key) == _script(key) and normalize.digits_of(other_key) == normalize.digits_of(key)):
                    ratio = difflib.SequenceMatcher(None, key, other_key).ratio()
                    if ratio >= normalize.FUZZY_FLAG_RATIO:
                        self._flagged.add(pair)
                        self.conflicts.append(Conflict("fuzzy_candidate", label, other_label, entity.entity_id, other.entity_id, round(ratio, 3)))
