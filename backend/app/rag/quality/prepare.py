"""How a chunk's text is presented to the model (the context builder calls this for every candidate). With every A5 feature off it returns the
chunk text unchanged. The original text always travels with the item, and the A3 checks verify every quote against it, so presentation can
never create citable text that is not in the real chunk."""
from dataclasses import dataclass
from typing import Mapping

from app.rag.models import Candidate
from app.rag.quality.compression import compress
from app.rag.quality.tables import parse_table, render_table, render_unrecovered
from app.rag.settings import RagSettings


@dataclass(frozen=True)
class Prepared:
    text: str
    table: bool = False
    compressed: bool = False


def looks_like_table(candidate: Candidate) -> bool:
    return bool(candidate.metadata.get("has_table")) or candidate.content.count("|") >= 4 and "\n" in candidate.content


class EvidencePreparer:
    def __init__(self, settings: RagSettings) -> None:
        self.settings = settings

    def prepare(self, candidate: Candidate, question: str, protected: Mapping[int, str]) -> Prepared:
        q = self.settings.quality
        if q.table_context_enabled and looks_like_table(candidate):
            table = parse_table(candidate.content)
            if table is None:
                return Prepared(render_unrecovered(candidate.content))
            return Prepared(render_table(table, question, q.table_max_rows, candidate.section_title, candidate.page_start), table=True)
        if q.compression_enabled:
            result = compress(candidate.content, question, protected.values(), q.compression_min_sentences)
            return Prepared(result.text, compressed=result.changed)
        return Prepared(candidate.content)
