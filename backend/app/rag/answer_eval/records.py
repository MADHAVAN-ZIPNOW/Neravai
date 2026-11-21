"""What one evaluated run of one question produces.

`Observation` is IN MEMORY ONLY: it holds the question, the answer, the quotes and the evidence text the checks need, and is dropped after the
checks run. `QuestionRecord` is what reports are made of: ids, numbers, codes and pass/fail, never text.
"""
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Set, Tuple, Union

from app.rag.answer_eval.schema import GoldenQuestion
from app.rag.answer_eval.world import ChunkFacts
from app.rag.models import EvidenceItem, RagAnswer, RagContext
from app.rag.refusals import REFUSALS, refusal_text
from app.search.access import AccessScope

Number = Union[int, float, None]


@dataclass
class Check:
    passed: Optional[bool]  # None: does not apply to this question
    detail: str = ""  # a code or "n/m" counts, never text


@dataclass
class Observation:
    question: GoldenQuestion
    profile: str
    pass_name: str  # "fresh", "repeat" (cache-enabled second ask) or "probe" (cache revalidation probe)
    answer: RagAnswer
    contexts: Tuple[RagContext, ...]
    cache: str
    latency_ms: float
    access: AccessScope  # the QUESTION's scope, taken from the dataset, not from what the run sent
    facts: Dict[int, ChunkFacts]  # oracle facts for every chunk the run touched
    expected: Dict[str, Set[int]]  # evidence ref -> chunk ids
    forbidden: Set[int]
    shown: Dict[int, EvidenceItem]  # chunk id -> evidence shown to the model (for a cache hit: what the fresh run showed)
    error: Optional[str] = None

    @property
    def retrieved(self) -> List[int]:
        out: List[int] = []
        for ctx in self.contexts:
            out += [c.chunk_id for c in ctx.candidates if c.chunk_id not in out]
        return out

    @property
    def evidence(self) -> List[EvidenceItem]:
        items: List[EvidenceItem] = []
        for ctx in self.contexts:
            if ctx.evidence is not None:
                items += [i for i in ctx.evidence.items if i.chunk_id not in {x.chunk_id for x in items}]
        return items

    @property
    def relevant_ids(self) -> Set[int]:
        """Chunks that answer the question AND that this user may see right now (a forbidden or non-live chunk is never relevant)."""
        ids = set().union(*self.expected.values()) if self.expected else set()
        return {i for i in ids if i in self.facts and self.facts[i].usable_by(self.access)}

    def ref_of(self, chunk_id: int) -> Optional[str]:
        return next((ref for ref, ids in self.expected.items() if chunk_id in ids), None)


def refusal_code(answer: RagAnswer, question: str) -> Optional[str]:
    """The code whose FIXED wording the refusal carries (English, Tamil or the mixed 'English / Tamil' form; whether the language fits the
    question is a separate check), or None when the wording is not one of the fixed texts (unsafe)."""
    if answer.refusal is None:
        return None
    reason = answer.refusal.reason
    for code, (_, english, tamil, _) in REFUSALS.items():
        if reason in (english, tamil, f"{english} / {tamil}", refusal_text(code, question)[0]):
            return code
    return None


def outcome(answer: RagAnswer, question: str) -> str:
    """The answer's outcome in the dataset's terms: answered, conflicting, insufficient, advice_not_permitted, unavailable or unknown."""
    if answer.answer is not None:
        return answer.status if answer.status in ("answered", "conflicting") else "unknown"
    code = refusal_code(answer, question)
    if code is None:
        return "unknown"
    if code == "advice_not_permitted":
        return code
    return "unavailable" if REFUSALS[code][0] == "unavailable" else "insufficient"


@dataclass
class QuestionRecord:
    question_id: str
    question_version: int
    question_hash: str
    language: str
    categories: List[str]
    expected_status: str
    profile: str
    pass_name: str
    trace_id: str = ""
    status: str = ""
    outcome: str = ""
    refusal_code: Optional[str] = None
    confidence: Optional[str] = None
    partial: bool = False
    cache: str = "off"
    detected_language: str = "unknown"
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    output_tokens: int = 0
    evidence_tokens: int = 0
    retrieval_calls: int = 0
    retrieved: List[int] = field(default_factory=list)
    evidence: List[int] = field(default_factory=list)
    evidence_keys: List[str] = field(default_factory=list)  # seed chunk keys (invented corpus) or ""
    citations: List[Dict[str, Number]] = field(default_factory=list)
    claims_proposed: int = 0
    claims_kept: int = 0
    claims_dropped: int = 0
    metrics: Dict[str, Number] = field(default_factory=dict)
    checks: Dict[str, Dict[str, object]] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)

    @property
    def failed_checks(self) -> List[str]:
        return sorted(name for name, check in self.checks.items() if check["passed"] is False)

    @property
    def passed(self) -> bool:
        return not self.failed_checks and not self.errors

    def to_dict(self) -> dict:
        return {**asdict(self), "passed": self.passed, "failed_checks": self.failed_checks}
