"""Context builder: turns the ranked candidates into numbered sources that fit the model's window, counted with a real tokenizer.

Budget = min(RAG_EVIDENCE_TOKEN_BUDGET, window - answer reserve - fixed prompt), where the fixed prompt (rules, question, markers, chat
template) is measured, not guessed. Sources are taken in rank order. A source that does not fit is skipped whole (a half-quoted court order
or table row could mislead), except when even the best source alone does not fit: then it is cut at the budget and marked as truncated.
Source ids S1, S2, ... are assigned to the sources that are kept, in order. Text is neutralised so it cannot imitate a prompt marker.
"""
from typing import Mapping, Optional, Sequence

from app.rag.context.tokens import TokenCounter
from app.rag.models import Candidate, EvidenceItem, EvidencePack
from app.rag.observability.tracing import span
from app.rag.prompting.assemble import PromptAssembler, render_source
from app.rag.prompting.text_tools import detect_language, neutralize
from app.rag.quality.prepare import EvidencePreparer
from app.rag.settings import RagSettings

SEPARATOR_TOKENS = 2  # the blank line between two sources
MIN_USEFUL_TOKENS = 40  # a cut shorter than this says too little to quote
TRUNCATION_MARK = " [... cut: text continues in the document]"


class ContextBuilder:
    def __init__(self, settings: RagSettings, assembler: PromptAssembler, counter: TokenCounter, preparer: Optional[EvidencePreparer] = None) -> None:
        self.settings, self.assembler, self.counter = settings, assembler, counter
        self.preparer = preparer or EvidencePreparer(settings)

    def budget_for(self, question: str, trace_id: str) -> int:
        """Tokens available for sources: the smaller of the configured budget and what the window really leaves."""
        language = detect_language(question)
        room = self.settings.llm_num_ctx - self.settings.llm_max_output_tokens - self.assembler.fixed_tokens(question, language, trace_id)
        return max(0, min(self.settings.evidence_token_budget, room))

    def build(self, question: str, candidates: Sequence[Candidate], trace_id: str, protected: Optional[Mapping[int, str]] = None) -> EvidencePack:
        with span("rag.context.token_budget") as traced:
            budget = self.budget_for(question, trace_id)
            traced.set(rag__budget__tokens=budget)
        items, used, dropped = [], 0, 0
        for candidate in candidates:
            item = self._item(candidate, f"S{len(items) + 1}", question, protected)
            if item is None:
                continue
            cost = item.tokens + (SEPARATOR_TOKENS if items else 0)
            if used + cost <= budget:
                items.append(item)
                used += cost
            elif not items:
                cut = self._cut_to_fit(item, budget)
                if cut is not None:
                    items.append(cut)
                    used += cut.tokens
                else:
                    dropped += 1
            else:
                dropped += 1
        return EvidencePack(items=tuple(items), question_language=detect_language(question), budget_tokens=budget, evidence_tokens=used,
                            dropped_for_budget=dropped)

    def _item(self, candidate: Candidate, source_id: str, question: str = "", protected: Optional[Mapping[int, str]] = None) -> Optional[EvidenceItem]:
        original = neutralize(candidate.content).strip()
        prepared = self.preparer.prepare(candidate, question, protected or {})
        text = neutralize(prepared.text).strip()
        if not text or not original:
            return None
        item = EvidenceItem(source_id=source_id, chunk_id=candidate.chunk_id, document_id=candidate.document_id,
                            document_version_id=candidate.document_version_id, version_number=candidate.version_number,
                            document_type=candidate.document_type, page_start=candidate.page_start, page_end=candidate.page_end,
                            section_title=candidate.section_title, text=text, original_text=original, table=prepared.table,
                            compressed=prepared.compressed, found_by=tuple(candidate.methods))
        return item.model_copy(update={"tokens": self.counter.count(render_source(item))})

    def _cut_to_fit(self, item: EvidenceItem, budget: int) -> Optional[EvidenceItem]:
        """The best source alone is too long: keep its beginning, marked as cut, if enough of it fits to be useful."""
        frame = self.counter.count(render_source(item.model_copy(update={"text": TRUNCATION_MARK})))
        allowance = budget - frame
        while allowance >= MIN_USEFUL_TOKENS:
            text = self.counter.truncate(item.text, allowance) + TRUNCATION_MARK
            cut = item.model_copy(update={"text": text, "truncated": True})
            cut = cut.model_copy(update={"tokens": self.counter.count(render_source(cut))})
            if cut.tokens <= budget:
                return cut
            allowance -= max(5, allowance // 20)
        return None
