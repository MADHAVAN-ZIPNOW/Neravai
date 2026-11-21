"""Builds the model messages: system rules, the question and the evidence are three separate parts with strict markers.

  system message   the rules (from the versioned template), never any document or user text
  user message     the question between its own markers, then the sources between theirs
Every marker carries a per-request boundary id, so text inside a document cannot close a section it does not own; document and question
text is also neutralised (text_tools.neutralize), so it cannot imitate a marker or a source frame at all.
"""
import hashlib
from dataclasses import dataclass
from typing import Dict, List, Sequence

from app.rag.context.tokens import CHAT_TEMPLATE_OVERHEAD, TokenCounter
from app.rag.models import EvidenceItem
from app.rag.prompting.registry import PromptTemplate
from app.rag.prompting.text_tools import Language, neutralize, one_line
from app.rag.settings import RagSettings


@dataclass(frozen=True)
class PromptBundle:
    messages: List[Dict[str, str]]
    prompt_tokens: int
    prompt_version: str
    prompt_hash: str


def boundary_for(trace_id: str) -> str:
    return hashlib.sha256(("rag-boundary:" + trace_id).encode("utf-8")).hexdigest()[:12]


def render_source(item: EvidenceItem) -> str:
    """One source block. Only numbers and short neutralised labels appear in the header; the text is already neutralised."""
    pages = str(item.page_start) if item.page_start == item.page_end else f"{item.page_start}-{item.page_end}"
    header = [f"=== SOURCE {item.source_id} ===", f"document: {item.document_id}   version: {item.version_number or '-'}   pages: {pages}"]
    if item.document_type:
        header.append(f"type: {one_line(item.document_type, 40)}")
    if item.section_title:
        header.append(f"section: {one_line(item.section_title)}")
    return "\n".join(header + ["text:", item.text, f"=== END SOURCE {item.source_id} ==="])


def render_evidence(items: Sequence[EvidenceItem]) -> str:
    return "\n\n".join(render_source(item) for item in items) if items else "(no sources)"


class PromptAssembler:
    def __init__(self, settings: RagSettings, template: PromptTemplate, counter: TokenCounter) -> None:
        self.settings, self.template, self.counter = settings, template, counter

    def _system(self, boundary: str, language: Language) -> str:
        policy = self.template.advice_policy["allowed" if self.settings.allow_legal_advice else "forbidden"]
        return self.template.render_system({"boundary": boundary, "advice_policy": policy, "max_claims": str(self.settings.answer_max_claims),
                                            "answer_language": self.template.languages[language]})

    def _user(self, boundary: str, language: Language, question: str, evidence: str) -> str:
        return self.template.render_user({"boundary": boundary, "question": neutralize(question), "evidence": evidence,
                                          "answer_language": self.template.languages[language]})

    def fixed_tokens(self, question: str, language: Language, trace_id: str) -> int:
        """Tokens used by everything except the sources: rules, question, markers and the chat template."""
        boundary = boundary_for(trace_id)
        text = self._system(boundary, language) + self._user(boundary, language, question, "")
        return self.counter.count(text) + CHAT_TEMPLATE_OVERHEAD

    def build(self, question: str, language: Language, items: Sequence[EvidenceItem], trace_id: str) -> PromptBundle:
        boundary = boundary_for(trace_id)
        system = self._system(boundary, language)
        user = self._user(boundary, language, question, render_evidence(items))
        tokens = self.counter.count(system) + self.counter.count(user) + CHAT_TEMPLATE_OVERHEAD
        return PromptBundle(messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], prompt_tokens=tokens,
                            prompt_version=self.template.version, prompt_hash=self.template.content_hash)
