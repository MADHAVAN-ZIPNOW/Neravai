"""The ingestion report and the extraction-quality summary. Counts, codes and chunk ids only: never chunk text, names, quotes or identifiers,
so the report can be shared and logged. (The reviewable extractions, which do contain names, go to a separate local-only file.)"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List

BUCKETS = ("0.5-0.6", "0.6-0.7", "0.7-0.8", "0.8-0.9", "0.9-1.0")


def bucket(confidence: float) -> str:
    index = min(4, max(0, int((confidence - 0.5) * 10)))
    return BUCKETS[index]


@dataclass
class ChunkOutcome:
    chunk_id: int
    document_id: int
    language: str
    status: str                       # extracted | extraction_failed
    failure_code: str = ""
    pii_masked: int = 0
    entities: int = 0
    relationships: int = 0
    rejected: Dict[str, int] = field(default_factory=dict)
    uncertain: int = 0
    mean_confidence: float = 0.0
    from_cache: bool = False


@dataclass
class IngestReport:
    mode: str                         # dry-run | write
    kg_env: str
    extractor: str
    sample_requested: int
    chunks_read: int = 0              # live chunks in the database
    chunks_visible: int = 0           # inside the ingestion scope
    chunks_eligible: int = 0          # usable access metadata, long enough
    chunks_selected: int = 0          # the sample
    chunks_skipped: Dict[str, int] = field(default_factory=dict)
    access_denied_chunks: int = 0
    outcomes: List[ChunkOutcome] = field(default_factory=list)
    entities_unique: int = 0
    entity_mentions: int = 0
    relationships: int = 0
    duplicate_mentions_merged: int = 0
    merges: Dict[str, int] = field(default_factory=dict)
    conflicts: List[Dict[str, Any]] = field(default_factory=list)
    confidence_entities: Dict[str, int] = field(default_factory=dict)
    confidence_relationships: Dict[str, int] = field(default_factory=dict)
    entities_by_label: Dict[str, int] = field(default_factory=dict)
    relationships_by_type: Dict[str, int] = field(default_factory=dict)
    written: Dict[str, int] = field(default_factory=dict)     # graph counters (write mode only)
    batches: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def failures(self) -> Dict[str, int]:
        return dict(Counter(o.failure_code for o in self.outcomes if o.status == "extraction_failed"))

    def rejections(self) -> Dict[str, int]:
        total: Counter = Counter()
        for outcome in self.outcomes:
            total.update(outcome.rejected)
        return dict(total)

    def language_coverage(self) -> Dict[str, Dict[str, int]]:
        table: Dict[str, Dict[str, int]] = defaultdict(lambda: {"chunks": 0, "extracted": 0, "with_entities": 0, "entities": 0, "relationships": 0})
        for outcome in self.outcomes:
            row = table[outcome.language]
            row["chunks"] += 1
            if outcome.status == "extracted":
                row["extracted"] += 1
                row["with_entities"] += 1 if outcome.entities else 0
                row["entities"] += outcome.entities
                row["relationships"] += outcome.relationships
        return dict(table)

    def quality(self) -> Dict[str, Any]:
        accepted = sum(o.entities + o.relationships for o in self.outcomes)
        rejected = sum(self.rejections().values())
        extracted = [o for o in self.outcomes if o.status == "extracted"]
        return {
            "items_accepted": accepted,
            "items_rejected_by_validation": rejected,
            "grounded_rate": round(accepted / (accepted + rejected), 3) if accepted + rejected else None,
            "chunks_with_no_entities": sum(1 for o in extracted if not o.entities),
            "relationships_per_chunk": round(sum(o.relationships for o in extracted) / len(extracted), 2) if extracted else None,
            "uncertain_items": sum(o.uncertain for o in self.outcomes),
            "rejection_codes": self.rejections(),
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode, "kg_env": self.kg_env, "extractor": self.extractor, "sample_requested": self.sample_requested,
            "chunks_read": self.chunks_read, "chunks_visible": self.chunks_visible, "chunks_eligible": self.chunks_eligible,
            "chunks_selected": self.chunks_selected, "chunks_skipped": self.chunks_skipped, "access_denied_chunks": self.access_denied_chunks,
            "extraction_failures": self.failures(), "extraction_failure_count": sum(self.failures().values()),
            "entities_unique": self.entities_unique, "entity_mentions": self.entity_mentions, "relationships": self.relationships,
            "entities_created": self.written.get("entity_nodes_created", self.entities_unique if self.mode == "dry-run" else None),
            "relationships_created": self.written.get("edges_created", self.relationships if self.mode == "dry-run" else None),
            "duplicates_avoided": {"duplicate_mentions_merged": self.duplicate_mentions_merged, "merges_by_kind": self.merges,
                                   "already_in_graph": self.written.get("entities_already_in_graph")},
            "conflicts_for_review": self.conflicts,
            "confidence_distribution": {"entities": self.confidence_entities, "relationships": self.confidence_relationships},
            "entities_by_label": self.entities_by_label, "relationships_by_type": self.relationships_by_type,
            "language_coverage": self.language_coverage(), "quality": self.quality(),
            "graph_written": self.written, "batches": self.batches, "errors": self.errors,
            "chunks": [vars(o) for o in self.outcomes],
        }

    def to_markdown(self) -> str:
        data = self.to_dict()
        lines = [f"# KG ingestion report ({self.mode}, env `{self.kg_env}`)", "",
                 f"- extractor: `{self.extractor}`", f"- chunks: read {self.chunks_read}, visible {self.chunks_visible}, eligible {self.chunks_eligible}, "
                 f"selected {self.chunks_selected} (requested {self.sample_requested})",
                 f"- skipped: {self.chunks_skipped or 'none'}; access denied: {self.access_denied_chunks}",
                 f"- extraction failures: {data['extraction_failures'] or 'none'}",
                 f"- entities: {self.entities_unique} unique from {self.entity_mentions} mentions; relationships: {self.relationships}",
                 f"- duplicates avoided: {data['duplicates_avoided']}", f"- conflicts for review: {len(self.conflicts)}",
                 f"- confidence (entities): {self.confidence_entities}; (relationships): {self.confidence_relationships}",
                 f"- by label: {self.entities_by_label}; by relationship: {self.relationships_by_type}", "",
                 "## Language coverage", ""]
        for language, row in sorted(self.language_coverage().items()):
            lines.append(f"- {language}: {row}")
        lines += ["", "## Extraction quality", ""] + [f"- {key}: {value}" for key, value in self.quality().items()]
        if self.written:
            lines += ["", "## Graph writes", "", f"- {self.written}", f"- batches: {self.batches}"]
        if self.errors:
            lines += ["", "## Errors", ""] + [f"- {code}" for code in self.errors]
        return "\n".join(lines) + "\n"
