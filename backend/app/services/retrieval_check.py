"""Does a question find the right text? Builds test questions from stored chunks and checks what comes back.

There is no search module yet, so this is the only measure of whether stored text can be FOUND. It only reads.
The questions are keyword-style and built from the stored text itself, so it is a fair floor for a real search,
not a promise about real users' questions.
"""
import random
import re
from collections import defaultdict
from typing import Dict, List, Optional

from app.db.chunks_repo import vector_literal
from app.db.connection import db
from app.pipeline.chunker import find_table_header, split_sentences
from app.pipeline.text_quality import is_tamil

SAMPLE_SIZE = 60
TOP_K = 5
MIN_CHUNK_TOKENS = 60
QUERY_WORDS = 8  # a text question keeps this many of the sentence's longest (most distinctive) words
MIN_SENTENCE_WORDS = 8
MAX_MISSES_SHOWN = 5
SEED = 11
CANDIDATES_SQL = (
    "SELECT c.id, c.content FROM document_chunks c WHERE c.embedding IS NOT NULL AND c.token_count >= %s "
    "AND c.embedding_model_version NOT LIKE '%%~staging%%' ORDER BY md5(c.id::text || %s) LIMIT %s"
)
SEARCH_SQL = (
    "SELECT c.id, c.content FROM document_chunks c WHERE c.embedding IS NOT NULL "
    "AND c.embedding_model_version NOT LIKE '%%~staging%%' ORDER BY c.embedding <=> %s::vector LIMIT %s"
)


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def script_of(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    tamil = sum(1 for c in letters if is_tamil(c))
    return "tamil" if letters and tamil / len(letters) > 0.3 else "english"


def keywords_of(sentence: str) -> str:
    """The sentence's longest words, kept in their original order: what a person might type into a search box."""
    words = [w.strip(".,;:()[]\"'") for w in sentence.split()]
    longest = sorted(set(w for w in words if len(w) > 3), key=len, reverse=True)[:QUERY_WORDS]
    return " ".join(w for w in words if w in longest)


def table_rows(content: str) -> List[str]:
    return [line for line in content.split("\n") if line.count("|") >= 3]


def make_table_probe(content: str, rng: random.Random) -> Optional[dict]:
    """Ask for a row by its first cells plus a column name, as someone looking up a table row would."""
    header = find_table_header(content)
    data = [r for r in table_rows(content) if r != header and any(ch.isdigit() for ch in r)]
    if not header or not data:
        return None
    row = rng.choice(data)
    keys = [c.strip() for c in row.split("|") if c.strip()][:2]
    columns = [c.strip() for c in header.split("|") if c.strip()]
    if len(keys) < 2 or not columns:
        return None
    return {"kind": "table", "query": f"{' '.join(keys)} {rng.choice(columns)}", "marker": squash(row)}


def make_text_probe(content: str, rng: random.Random) -> Optional[dict]:
    sentences = [s for s in split_sentences(content) if len(s.split()) >= MIN_SENTENCE_WORDS]
    middle = sentences[1:-1] if len(sentences) > 2 else sentences  # first and last may be repeated overlap
    if not middle:
        return None
    sentence = rng.choice(middle)
    return {"kind": "text", "query": keywords_of(sentence), "marker": squash(sentence)}


def make_probe(chunk_id: int, content: str, rng: random.Random) -> Optional[dict]:
    is_table = len(table_rows(content)) >= 3
    probe = make_table_probe(content, rng) if is_table else make_text_probe(content, rng)
    if probe and probe["query"].strip():
        return {**probe, "chunk_id": chunk_id, "script": script_of(content)}
    return None


def found_rank(marker: str, results: List[str]) -> Optional[int]:
    """1-based position of the first returned chunk that contains the source text (so overlap copies count too)."""
    for position, content in enumerate(results, start=1):
        if marker in squash(content):
            return position
    return None


def evaluate(ranks: List[Optional[int]]) -> dict:
    total = len(ranks)
    if not total:
        return {"probes": 0, "hit_at_1": None, "hit_at_5": None, "mrr": None}
    return {"probes": total,
            "hit_at_1": round(sum(1 for r in ranks if r == 1) / total, 3),
            "hit_at_5": round(sum(1 for r in ranks if r is not None and r <= TOP_K) / total, 3),
            "mrr": round(sum(1 / r for r in ranks if r) / total, 3)}


def embed_queries(queries: List[str]):
    from app.pipeline.embed_stage import get_model

    return get_model().encode([f"query: {q}" for q in queries], batch_size=16, normalize_embeddings=True,
                              convert_to_numpy=True)


def run_check() -> dict:
    rng = random.Random(SEED)
    with db() as conn:
        rows = conn.execute(CANDIDATES_SQL, (MIN_CHUNK_TOKENS, str(SEED), SAMPLE_SIZE * 3)).fetchall()
        probes = [p for p in (make_probe(r["id"], r["content"], rng) for r in rows) if p][:SAMPLE_SIZE]
        if not probes:
            return {"probes": 0, "note": "Nothing stored yet that can be tested."}
        vectors = embed_queries([p["query"] for p in probes])
        ranks, groups, misses = [], defaultdict(list), []
        for probe, vector in zip(probes, vectors):
            found = [r["content"] for r in conn.execute(SEARCH_SQL, (vector_literal(vector), TOP_K)).fetchall()]
            rank = found_rank(probe["marker"], found)
            ranks.append(rank)
            groups[f"{probe['kind']}"].append(rank)
            groups[f"{probe['script']}"].append(rank)
            if rank is None and len(misses) < MAX_MISSES_SHOWN:
                misses.append({"query": probe["query"], "kind": probe["kind"], "expected": probe["marker"][:160]})
    groups_summary: Dict[str, dict] = {name: evaluate(values) for name, values in groups.items()}
    return {**evaluate(ranks), "by_group": groups_summary, "misses": misses, "top_k": TOP_K}
