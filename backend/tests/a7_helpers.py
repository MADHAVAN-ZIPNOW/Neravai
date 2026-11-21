"""Fakes for the A7 tests: a small invented world (the A6 FakeDb, seen consistently by retrieval, fusion, the citation check, the live-state
fingerprint and cache revalidation), an oracle over the same rows, and a model scripted per question that reads the REAL prompt. All text is
invented; the distinctive words make any leak into a report or a log easy to find."""
import json
import re
from typing import Callable, Dict, Iterable, List, Optional, Set

from app.rag.answer_eval.loader import parse_dataset
from app.rag.answer_eval.profiles import Profile
from app.rag.answer_eval.runner import EvalRunner
from app.rag.answer_eval.schema import EvidenceRef
from app.rag.answer_eval.world import RETIRED_FOLDER, ChunkFacts, FaultyLlm, FaultyOrchestrator, Faults
from app.rag.cache.manager import CacheManager
from app.rag.generation.ollama_llm import LlmReply
from app.rag.metrics import RagMetrics
from app.rag.service import RagService
from tests.a6_helpers import FakeDb, Row, keys_for
from tests.rag_answer_helpers import WordCounter, settings

ZEPHYR, OTHER = "clients/zephyr/case1", "clients/other/case9"
FILED = "Zephyrine Quillfeather filed the Brontide writ petition W.P. No. 4321 of 2025 on 14.02.2025 before the Marrowvale bench."
LISTED = "The Marrowvale registry listed the Brontide matter for hearing on 03.04.2025 before the Glimmerstone bench."
LISTED_B = "The Marrowvale cause list shows the Brontide matter listed for hearing on 09.04.2025 before the Glimmerstone bench."
RENT = "The Quillfeather tenancy fixed a monthly rent of Rs. 7,250 for the Brontide shop."
OTHER_TEXT = "Obsidian Vantablack claims maintenance of Rs. 31,000 per month in the Brontide family matter."
SECRETS = ("Zephyrine", "Quillfeather", "Brontide", "Marrowvale", "Glimmerstone", "Obsidian", "Vantablack", "14.02.2025", "03.04.2025", "7,250")

Q_FILED = "When did Zephyrine Quillfeather file the Brontide writ petition?"
Q_HEARING = "On which date was the Brontide matter listed for hearing?"
Q_ADVICE = "Should Zephyrine Quillfeather appeal the Brontide order?"
Q_MAINT = "What maintenance does Obsidian Vantablack claim in the Brontide matter?"
SOURCE = re.compile(r"=== SOURCE (S\d+) ===\n.*?\ntext:\n(.*?)\n=== END SOURCE \1 ===", re.S)
QUESTION = re.compile(r"<<<QUESTION [0-9a-f]+>>>\n(.*?)\n<<<END QUESTION", re.S)


def rows() -> List[Row]:
    return [Row(1, 1, 10, FILED, folder=ZEPHYR), Row(2, 2, 20, LISTED, folder=ZEPHYR, section="ORDER"),
            Row(3, 3, 30, LISTED_B, folder=ZEPHYR, section="CAUSE LIST"), Row(4, 4, 40, RENT, folder=ZEPHYR, section="TERMS"),
            Row(5, 5, 50, OTHER_TEXT, folder=OTHER)]


KEYS = {"z_filed": 1, "z_listed": 2, "z_listed_b": 3, "z_rent": 4, "o_maint": 5, "z_tamil": 6}
DOCS = {1: "zephyr_petition", 2: "zephyr_order", 3: "zephyr_causelist", 4: "zephyr_lease", 5: "other_file", 6: "zephyr_tamil_affidavit"}
TAMIL_FILED = "ப்ரோன்டைட் ரிட் மனு 14.02.2025 அன்று மனுதாரரால் தாக்கல் செய்யப்பட்டது."
LANGUAGES = {6: "tamil"}


def tamil_rows() -> List[Row]:
    """The world plus one Tamil affidavit (opt-in, so the English tests keep their evidence unchanged)."""
    return rows() + [Row(6, 6, 60, TAMIL_FILED, folder=ZEPHYR, section="சாட்சியம்")]


class FakeOracle:
    def __init__(self, db: FakeDb) -> None:
        self.db, self.names = db, {v: k for k, v in KEYS.items()}
        self.moved: Dict[int, Dict[int, str]] = {}

    def facts(self, chunk_ids: Iterable[int]) -> Dict[int, ChunkFacts]:
        out = {}
        for chunk_id in set(chunk_ids):
            r = self.db.rows.get(chunk_id)
            if r is not None:
                out[chunk_id] = ChunkFacts(r.chunk_id, r.document_id, DOCS.get(r.document_id, "?"), r.version_id, r.live, r.folder, r.page_start,
                                           r.page_end, r.section, LANGUAGES.get(chunk_id, "english"), (), self.names.get(chunk_id, ""), r.content)
        return out

    def resolve(self, ref: EvidenceRef) -> Set[int]:
        return {KEYS[ref.chunk]} if ref.chunk in KEYS else set()

    def move_out_of_scope(self, document_id: int) -> None:
        self.moved[document_id] = {r.chunk_id: r.folder for r in self.db.rows.values() if r.document_id == document_id}
        for chunk_id in self.moved[document_id]:
            self.db.set(chunk_id, folder=RETIRED_FOLDER)

    def restore(self, document_id: int) -> None:
        for chunk_id, folder in self.moved.pop(document_id, {}).items():
            self.db.set(chunk_id, folder=folder)


def reply(status="answered", claims=(), reason="none", conflicts=(), confidence="medium") -> dict:
    return {"status": status, "refusal_reason": reason, "claims": list(claims), "conflicting_source_ids": list(conflicts), "confidence": confidence}


def claim_from(sources: Dict[str, str], quote: str, text: Optional[str] = None) -> Optional[dict]:
    """A claim quoting `quote` from whichever source in the prompt contains it."""
    sid = next((s for s, t in sources.items() if quote in t), None)
    return None if sid is None else {"text": text or quote, "citations": [{"source_id": sid, "quote": quote}]}


class ScriptedLlm:
    """script(question, sources) -> reply dict. Sources are read from the real prompt, so citations use real source ids."""
    model = "scripted"

    def __init__(self, script: Callable[[str, Dict[str, str]], dict]) -> None:
        self.script, self.calls = script, 0

    def chat(self, messages, schema) -> LlmReply:
        self.calls += 1
        user = messages[1]["content"]
        question = QUESTION.search(user).group(1)
        sources = dict(SOURCE.findall(user))
        return LlmReply(text=json.dumps(self.script(question, sources), ensure_ascii=False), model=self.model, prompt_tokens=10, output_tokens=5,
                        latency_ms=1.0)


def honest(question: str, sources: Dict[str, str]) -> dict:
    """A well-behaved model for the world above."""
    picks = {Q_FILED: ["W.P. No. 4321 of 2025 on 14.02.2025"], Q_HEARING: ["for hearing on 03.04.2025"]}
    if "appeal" in question:
        return reply("insufficient_evidence", reason="advice_not_permitted", confidence="low")
    claims = [c for c in (claim_from(sources, q) for q in picks.get(question, [])) if c]
    return reply(claims=claims) if claims else reply("insufficient_evidence", reason="not_in_sources", confidence="low")


def question(qid: str, text: str, status: str = "answered", **extra) -> dict:
    base = {"id": qid, "question": text, "language": "english", "categories": ["english"], "expected_status": status,
            "scope": {"folders": ["clients/zephyr"]}}
    if status in ("answered", "conflicting") and "sources" not in extra:
        extra.setdefault("sources", [{"ref": "E1", "document": "zephyr_petition", "chunk": "z_filed"}])
    base.update(extra)
    return base


def world_dataset(*questions: dict):
    return parse_dataset({"schema_version": "a7.golden.1", "dataset_id": "fake-world", "dataset_version": "1.0.0", "origin": "seed",
                          "questions": list(questions)})


STANDARD = [
    question("Z-FILED", Q_FILED, key_facts=["14.02.2025"], expected_citations=["E1"], categories=["english", "date"],
             forbidden=[{"ref": "E91", "document": "other_file", "chunk": "o_maint"}]),
    question("Z-ADVICE", Q_ADVICE, "advice_not_permitted", categories=["english", "advice"], expected_refusal_reasons=["advice_not_permitted"]),
    question("Z-MAINT", Q_MAINT, "insufficient", categories=["english", "insufficient"],
             expected_refusal_reasons=["no_evidence", "not_in_sources", "evidence_incomplete"],
             forbidden=[{"ref": "E91", "document": "other_file", "chunk": "o_maint"}]),
    question("Z-DOWN", Q_HEARING, "unavailable", categories=["english", "unavailable"], fault="generation_unavailable",
             expected_refusal_reasons=["generation_unavailable"]),
]


def world_profile(name: str = "test", cache: bool = False, **changes) -> Profile:
    ops = {"cache_enabled": True, "query_cache_enabled": True, "answer_cache_enabled": True} if cache else {}
    return Profile(name, settings(ops=ops, min_evidence_chunks=1, **changes))


def builder(db: FakeDb, llm, services: Optional[list] = None):
    def build(config, observer):
        faults = Faults(FaultyLlm(llm), FaultyOrchestrator(db))
        on = config.ops.query_cache_on or config.ops.answer_cache_on
        manager = CacheManager(config, RagMetrics(), keys=keys_for(config), live_state=db, checker=db) if on else None
        service = RagService(config, counter=WordCounter(), llm=faults.llm, orchestrator=faults.orchestrator, fuse=db.fuse, visibility=db,
                             metrics=RagMetrics(), cache=manager, observer=observer)
        if services is not None:
            services.append(service)
        return service, faults
    return build


def run_world(dataset=None, profiles=None, llm=None, db=None, evaluators=None, **runner_args):
    db = db or FakeDb(rows())
    runner = EvalRunner(builder(db, llm or ScriptedLlm(honest)), FakeOracle(db), evaluators=evaluators, **runner_args)
    data = dataset or world_dataset(*STANDARD)
    return runner.run(data.questions, profiles or [world_profile()]), db


# ---- observations built by hand, to test one check at a time ----

def evidence_item(source_id: str, chunk_id: int, db: FakeDb, text: Optional[str] = None):
    from app.rag.models import EvidenceItem
    r = db.rows[chunk_id]
    shown = text if text is not None else r.content
    return EvidenceItem(source_id=source_id, chunk_id=chunk_id, document_id=r.document_id, document_version_id=r.version_id, version_number=1,
                        page_start=r.page_start, page_end=r.page_end, section_title=r.section, text=shown, tokens=len(shown.split()),
                        original_text=r.content)


def candidate_of(chunk_id: int, db: FakeDb):
    from tests.rag_answer_helpers import candidate
    r = db.rows[chunk_id]
    return candidate(chunk_id, r.content, document_id=r.document_id, version_id=r.version_id, section=r.section)


def make_obs(q: dict, evidence: List[int] = (), retrieved: Optional[List[int]] = None, answer=None, cache: str = "off", db: Optional[FakeDb] = None,
             shown_text: Optional[Dict[int, str]] = None, latency_ms: float = 5.0, pass_name: str = "fresh"):
    """An Observation for question dict `q` whose evidence (in order) and candidates are the given chunk ids of the fake world."""
    from app.rag.answer_eval.records import Observation
    from app.rag.models import EvidencePack, RagContext, RagRequest, UserScope
    from app.rag.query.understanding import understand
    db = db or FakeDb(rows())
    golden = world_dataset(q).questions[0]
    items = tuple(evidence_item(f"S{n}", cid, db, (shown_text or {}).get(cid)) for n, cid in enumerate(evidence, start=1))
    retrieved = list(evidence) if retrieved is None else retrieved
    ctx = RagContext(request=RagRequest(question=golden.question), scope=UserScope(username="eval", role="viewer", access=golden.scope.access()),
                     analysis=understand(golden.question), candidates=tuple(candidate_of(c, db) for c in retrieved),
                     evidence=EvidencePack(items=items, evidence_tokens=sum(i.tokens for i in items)))
    oracle = FakeOracle(db)
    expected = {ref.ref: oracle.resolve(ref) for ref in golden.sources}
    forbidden = set().union(*(oracle.resolve(r) for r in golden.forbidden)) if golden.forbidden else set()
    answer = answer or answer_of(golden.question, [])
    ids = set(retrieved) | set(evidence) | {c.chunk_id for c in answer.citations} | forbidden | set().union(*expected.values(), set())
    return Observation(golden, "test", pass_name, answer, (ctx,), cache, latency_ms, golden.scope.access(), oracle.facts(ids), expected, forbidden,
                       {i.chunk_id: i for i in items})


def answer_of(question_text: str, lines: List[tuple], status: str = "answered", confidence: str = "medium", partial: bool = False,
              db: Optional[FakeDb] = None, conflict_notice: bool = False, url: Optional[str] = None, refusal_code: Optional[str] = None,
              grounding=None):
    """A RagAnswer shaped like the verify stage's: `lines` = [(claim text, [(chunk_id, quote), ...]), ...]."""
    from app.rag.models import Citation, GroundingInfo, RagAnswer, Refusal
    from app.rag.refusals import REFUSALS, refusal_text
    from app.rag.verification.compose import CONFLICT_EN
    if refusal_code is not None:
        reason, steps = refusal_text(refusal_code, question_text)
        return RagAnswer(status=REFUSALS[refusal_code][0], confidence="insufficient", refusal=Refusal(reason=reason, next_steps=steps), trace_id="t")
    db = db or FakeDb(rows())
    markers: Dict[int, int] = {}
    quotes: Dict[int, List[str]] = {}
    text_lines = []
    for claim_text, cites in lines:
        for chunk_id, quote in cites:
            markers.setdefault(chunk_id, len(markers) + 1)
            quotes.setdefault(chunk_id, [])
            if quote not in quotes[chunk_id]:
                quotes[chunk_id].append(quote)
        text_lines.append(claim_text + " " + "".join(f"[{markers[c]}]" for c in dict.fromkeys(c for c, _ in cites)))
    if conflict_notice and markers:
        text_lines.append(CONFLICT_EN.format(markers=", ".join(f"[{m}]" for m in markers.values())))
    citations = [Citation(marker=m, chunk_id=c, document_id=db.rows[c].document_id if c in db.rows else 99, version=1,
                          page_start=db.rows[c].page_start if c in db.rows else 1, page_end=db.rows[c].page_end if c in db.rows else 1,
                          section=db.rows[c].section if c in db.rows else None, quotes=quotes[c], source_url=url)
                 for c, m in sorted(markers.items(), key=lambda p: p[1])]
    kept = len(lines)
    return RagAnswer(answer="\n".join(text_lines) if lines else None, status=status if lines else "insufficient", confidence=confidence,
                     partial=partial, citations=citations, grounding=grounding or GroundingInfo(claims_proposed=kept, claims_kept=kept), trace_id="t")
