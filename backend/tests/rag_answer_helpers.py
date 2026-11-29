"""Fakes for the answer-path tests: a word-based token counter, a scriptable model, a retrieval and fusion that return fixed candidates, and a
chunk-visibility check you can switch. Real components are used wherever the test is about them (prompting, verification, the pipeline)."""
import json
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from app.rag.generation.llm_types import LlmReply
from app.rag.models import Candidate, RagRequest, RetrievalResult, SearchRun, UserScope
from app.rag.service import RagService
from app.rag.settings import RagSettings
from app.search.access import UNRESTRICTED
from app.search.result_fusion.service import FusionOutcome

QUESTION = "When was the writ petition filed by Rajan?"
TAMIL_QUESTION = "மனுதாரர் ராஜன் மனுவை எப்போது தாக்கல் செய்தார்?"
SOURCE_1 = "The petitioner Rajan filed W.P. No. 1234 of 2024 on 12.03.2023 seeking refund of the court fee of Rs. 4.50."
SOURCE_2 = "The respondent opposed the refund and the matter was listed before the Madras High Court on 05.06.2024."


class WordCounter:
    """One token per whitespace-separated word: enough to test budget logic exactly. (The real tokenizer has its own tests.)"""

    def count(self, text: str) -> int:
        return len(text.split())

    def truncate(self, text: str, max_tokens: int) -> str:
        return " ".join(text.split()[:max(0, max_tokens)])


def settings(**changes: Any) -> RagSettings:
    base = {"endpoint_enabled": True, "evidence_token_budget": 2000, "llm_num_ctx": 4096, "min_quote_chars": 8}
    return RagSettings(**{**base, **changes})


def candidate(chunk_id: int, text: str, document_id: int = 1, version_id: int = 10, score: float = 0.5, pages=(1, 1), section: str = "FACTS",
              document_type: str = "petition") -> Candidate:
    return Candidate(chunk_id=chunk_id, document_id=document_id, document_version_id=version_id, version_number=1, document_type=document_type,
                     page_start=pages[0], page_end=pages[1], section_title=section, content=text, score=score, adjusted_score=score,
                     methods=("dense",), query_ids=("q0",))


def fusion_result(c: Candidate) -> dict:
    return {"chunk_id": c.chunk_id, "document_id": c.document_id, "document_version_id": c.document_version_id, "version_number": c.version_number,
            "content": c.content, "metadata": {"document_type": c.document_type}, "page_start": c.page_start, "page_end": c.page_end,
            "section_title": c.section_title, "rrf_score": c.score, "search_methods": list(c.methods), "query_ids": list(c.query_ids)}


class FakeOrchestrator:
    def __init__(self, hits: int = 2, unavailable: bool = False, degraded: bool = False) -> None:
        self.hits, self.unavailable, self.degraded, self.calls = hits, unavailable, degraded, 0

    def run(self, plan: Any, trace_id: str) -> RetrievalResult:
        self.calls += 1
        if self.unavailable:
            return RetrievalResult(lists={}, runs=(SearchRun(method="dense", status="error"),), degraded=True, unavailable=True,
                                   failed_components=("dense",))
        hits = tuple({"chunk_id": i + 1, "score": 0.5} for i in range(self.hits))
        runs = (SearchRun(method="dense", status="ok", hit_count=len(hits)),) + ((SearchRun(method="bm25", status="error"),) if self.degraded else ())
        return RetrievalResult(lists={"q0": {"dense": hits}}, runs=runs, degraded=self.degraded, failed_components=("bm25",) if self.degraded else ())


def fake_fuse(candidates: Sequence[Candidate]) -> Callable:
    def fuse(variations: Any, top_k: int, filters: Any) -> FusionOutcome:
        results = [fusion_result(c) for c in candidates]
        return FusionOutcome(results=results, total_unique_chunks=len(results), total_input_results=len(results), duplicate_groups=[],
                             suppressed_duplicates=[], trace_id="fusion")
    return fuse


class Visibility:
    """Chunk visibility you control: everything is visible except `hidden` chunk ids."""

    def __init__(self, hidden: Optional[Set[int]] = None) -> None:
        self.hidden, self.calls = set(hidden or ()), []

    def visible(self, chunks, scope) -> Set[int]:
        pairs = list(chunks)
        self.calls.append((pairs, scope))
        return {chunk_id for chunk_id, _ in pairs if chunk_id not in self.hidden}


def model_json(claims: Sequence[dict] = (), status: str = "answered", reason: str = "none", confidence: str = "medium", conflicts: Sequence[str] = (),
               follow_ups: Sequence[str] = ()) -> str:
    return json.dumps({"status": status, "refusal_reason": reason, "claims": list(claims), "conflicting_source_ids": list(conflicts),
                       "confidence": confidence, "follow_up_questions": list(follow_ups)})


def claim(text: str, source_ids: Sequence[str], quote: str) -> dict:
    return {"text": text, "citations": [{"source_id": sid, "quote": quote} for sid in source_ids]}


GOOD_CLAIM = claim("The petition was filed on 12.03.2023.", ["S1"], "filed W.P. No. 1234 of 2024 on 12.03.2023")


class FakeLlm:
    """Replies with fixed JSON text, or with whatever `responder(messages, schema)` returns; an Exception instance is raised instead."""

    def __init__(self, reply: Any = None, responder: Optional[Callable] = None, delay: float = 0.0) -> None:
        self.reply, self.responder, self.delay = reply, responder, delay
        self.calls: List[Tuple[list, dict]] = []
        self._lock = threading.Lock()

    def chat(self, messages: list, schema: dict) -> LlmReply:
        with self._lock:
            self.calls.append((messages, schema))
        if self.delay:
            import time
            time.sleep(self.delay)
        outcome = self.responder(messages, schema) if self.responder else self.reply
        if isinstance(outcome, BaseException):
            raise outcome
        return LlmReply(text=outcome, model="fake-claude", prompt_tokens=111, output_tokens=22, latency_ms=5.0)


def quote_from_prompt(messages: list, source_id: str = "S1", words: int = 8) -> str:
    """The first `words` words of a source's text, copied from the prompt the model really received."""
    user = messages[1]["content"]
    match = re.search(rf"=== SOURCE {source_id} ===\n.*?\ntext:\n(.*?)\n=== END SOURCE {source_id} ===", user, re.S)
    return " ".join(match.group(1).split()[:words])


def scope(role: str = "viewer", access: Any = UNRESTRICTED) -> UserScope:
    return UserScope(username="asha", role=role, access=access)


def service(candidates: Sequence[Candidate] = (), llm: Any = None, config: Optional[RagSettings] = None, visibility: Optional[Visibility] = None,
            orchestrator: Any = None, counter: Any = None, metrics: Any = None) -> RagService:
    from app.rag.metrics import RagMetrics
    return RagService(config or settings(), counter=counter or WordCounter(), llm=llm or FakeLlm(model_json()), orchestrator=orchestrator or FakeOrchestrator(),
                      fuse=fake_fuse(candidates), visibility=visibility or Visibility(), metrics=metrics or RagMetrics())


def ask(svc: RagService, question: str = QUESTION, filters: Optional[dict] = None, user: Optional[UserScope] = None):
    return svc.answer(RagRequest(question=question, filters=filters or {}), user or scope())


TWO_SOURCES = (candidate(1, SOURCE_1, document_id=1, version_id=10), candidate(2, SOURCE_2, document_id=2, version_id=20, score=0.4))
