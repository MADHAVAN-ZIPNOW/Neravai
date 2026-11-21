"""Draft candidate golden questions, with proposed evidence, for a lawyer to review. Nothing here is ever approved.

Candidates are built by simple rules from live chunks (case number, parties, court + date, and a few distinctive words), in the
language of the chunk. They are *drafts*: the proposed evidence is the chunk the question was built from, which makes them biased
towards findable questions, so a lawyer must correct, replace or reject them. Follow-up and clarification questions cannot be
drafted this way and are left for lawyers to write. Only counts are printed, never text.
"""
import random
import re
from typing import Callable, Dict, List, Optional

from app.db.chunks_repo import live_tag
from app.rag.eval.golden import GoldenQuestion, RelevanceLabel
from app.search.result_fusion.text import normalize_text, words_of

SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
MIN_SENTENCE_WORDS = 8
MAX_QUOTE_CHARS = 240
KEYWORDS = 5
ROWS_SQL = (
    "SELECT c.id, c.content, c.start_page, c.end_page, c.metadata, d.logical_key FROM document_chunks c "
    "JOIN document_versions v ON v.id = c.document_version_id AND v.version_status = 'ACTIVE' JOIN documents d ON d.id = c.document_id "
    "WHERE c.embedding_model_version = %(tag)s AND c.metadata->>'language' = %(language)s AND c.token_count >= 100 "
    "AND coalesce(c.metadata->>'document_type', '') <> ALL(%(excluded)s) {extra} "
    "ORDER BY md5(c.id::text || %(seed)s) LIMIT %(limit)s")
# Land records (patta, chitta, adangal) are 58% of the live corpus and almost all tables. Left in, they would supply most drafted
# questions, so they are excluded; a lawyer-chosen land-record category can be added on purpose later.
EXCLUDED_TYPES = ["land_record"]
STRATEGIES = {
    "case_number": "AND c.metadata->>'case_number' IS NOT NULL",
    "party": "AND c.metadata->>'petitioner' IS NOT NULL AND c.metadata->>'respondent' IS NOT NULL",
    "court_date": "AND c.metadata->>'court' IS NOT NULL AND c.metadata->>'document_date' IS NOT NULL",
    "keywords": "AND NOT coalesce((c.metadata->>'has_table')::boolean, false)",  # a question about running text, not a table row
}
TEMPLATES = {  # (strategy, language) -> question; Tamil wording is a starting point for the lawyer to correct
    ("case_number", "english"): "What is the relief sought in {case_number}?",
    ("case_number", "tamil"): "{case_number} வழக்கில் கோரப்பட்ட நிவாரணம் என்ன?",
    ("party", "english"): "What is the dispute between {petitioner} and {respondent}?",
    ("party", "tamil"): "{petitioner} மற்றும் {respondent} இடையிலான வழக்கு என்ன?",
    ("court_date", "english"): "Which matter was filed before {court} on {date}?",
    ("court_date", "tamil"): "{date} அன்று {court} முன் தாக்கல் செய்யப்பட்ட வழக்கு எது?",
    ("keywords", "english"): "What does the document say about {keywords}?",
    ("keywords", "tamil"): "{keywords} பற்றி ஆவணம் என்ன கூறுகிறது?",
    ("keywords", "mixed"): "What does the document say about {keywords}?",
}
INTENTS = {"case_number": "case_lookup", "party": "party_lookup", "court_date": "date_lookup", "keywords": "factual"}
TAGS = {"case_number": ["case_number"], "party": ["party_judge"], "court_date": ["date", "filtered"], "keywords": []}


def best_sentence(content: str) -> str:
    sentences = [s.strip() for s in SENTENCE_END.split(content) if len(s.split()) >= MIN_SENTENCE_WORDS]
    return (sentences[0] if sentences else content.strip())[:MAX_QUOTE_CHARS]


def distinctive_words(content: str, count: int = KEYWORDS) -> List[str]:
    """The longest, least repeated words of the chunk (long words are usually the specific ones)."""
    counts: Dict[str, int] = {}
    for word in words_of(content):
        if len(word) >= 5 and not word.isdigit():
            counts[word] = counts.get(word, 0) + 1
    return sorted(counts, key=lambda w: (counts[w], -len(w), w))[:count]


def build_question(strategy: str, row: dict, language: str, number: int) -> Optional[GoldenQuestion]:
    meta = row["metadata"] or {}
    fill = {"case_number": meta.get("case_number"), "petitioner": meta.get("petitioner"), "respondent": meta.get("respondent"),
            "court": meta.get("court"), "date": meta.get("document_date"), "keywords": " ".join(distinctive_words(row["content"]))}
    template = TEMPLATES.get((strategy, language))
    if not template or any(not fill.get(name) for name in re.findall(r"{(\w+)}", template)):
        return None
    entities = [fill[k] for k in ("case_number", "petitioner", "court") if strategy != "keywords" and fill.get(k) and "{" + k + "}" in template]
    filters = {"court": fill["court"], "date": fill["date"]} if strategy == "court_date" else {}
    return GoldenQuestion(
        question_id=f"D-{language[:2].upper()}-{number:03d}", question=template.format(**fill), language=language, intent=INTENTS[strategy],
        required_entities=entities, required_filters=filters, tags=TAGS[strategy], origin="drafted", review_status="draft",
        labels=[RelevanceLabel(document_key=row["logical_key"], page_start=row["start_page"], page_end=row["end_page"],
                               evidence_quote=best_sentence(row["content"]))],
        notes="auto-drafted from one chunk: the lawyer must verify the question and the evidence, and rewrite or reject it")


def draft_candidates(conn, counts: Dict[str, int], seed: int = 11, rows_for: Optional[Callable] = None) -> List[GoldenQuestion]:
    """Up to counts[language] drafts per language, spread over the strategies, from a seeded (repeatable) random sample."""
    rng = random.Random(seed)
    drafts: List[GoldenQuestion] = []
    for language, wanted in counts.items():
        strategies = [s for s in STRATEGIES if (s, language) in TEMPLATES]
        used_docs: set = set()
        for index in range(wanted if strategies else 0):
            start = index % len(strategies)  # rotate the kinds of question; if the data has none of one kind, try the next kind
            for strategy in strategies[start:] + strategies[:start]:
                question = pick_question(conn, language, strategy, f"{seed}-{language}-{index}", used_docs, len(drafts) + 1, rng, rows_for)
                if question:
                    drafts.append(question)
                    break
    return drafts


def pick_question(conn, language: str, strategy: str, seed: str, used_docs: set, number: int, rng: random.Random,
                  rows_for: Optional[Callable]) -> Optional[GoldenQuestion]:
    """One draft of this kind from a document not used yet, or None when the data has none."""
    rows = (rows_for or fetch_rows)(conn, language, strategy, seed=seed, limit=40)
    rng.shuffle(rows)
    for row in rows:
        if row["logical_key"] in used_docs:
            continue
        question = build_question(strategy, row, language, number)
        if question:
            used_docs.add(row["logical_key"])
            return question
    return None


def fetch_rows(conn, language: str, strategy: str, seed: str, limit: int) -> List[dict]:
    sql = ROWS_SQL.format(extra=STRATEGIES[strategy])
    return conn.execute(sql, {"tag": live_tag(), "language": language, "seed": seed, "limit": limit,
                              "excluded": EXCLUDED_TYPES}).fetchall()
