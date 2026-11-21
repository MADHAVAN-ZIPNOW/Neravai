"""Sparse (lexical) search over document_chunk_search.content_tsv, a Postgres full-text column with a GIN index.
It lives in a side table (kept in step with document_chunks by a trigger) so no migration ever has to rewrite document_chunks.

Text is parsed with the 'simple' configuration: no stemming and no stop words, so Tamil words, case numbers
(1234/2024), abbreviations (w.p) and party names match exactly as written. The relevance score is `ts_rank_cd`
(cover density), Postgres's built-in ranking. It rewards chunks where more of the query words appear and appear close
together (scaled to 0-1, no length dampening, see RANK_NORMALISATION), but unlike true BM25 it has no inverse-document-frequency term.
"""
import re
from typing import Dict, List, Optional, Tuple

from app.search.filters import SearchFilters, build_filter_sql
from app.search.rows import ACTIVE_VERSION_JOIN, CHUNK_COLUMNS, LIVE_CHUNK, live_params, to_hit

MODES = ("any", "all", "phrase", "websearch")
MAX_QUERY_TERMS = 32
# ts_rank_cd flag 32 = rank / (rank + 1): scores stay between 0 and 1 and the order is the raw cover-density order. Length
# normalisation (flag 1) is NOT used: chunks are already bounded to 100-500 tokens, and dividing by length made a long chunk
# holding all four query words score below short chunks holding two (0.08 vs 0.11 and 0.18, measured).
RANK_NORMALISATION = 32
# Words with no search value: left out in 'any' mode so they do not turn the search into "every chunk".
STOP_TERMS = frozenset(
    "a an and are as at be but by for from has have he her his i in is it its of on or she that the their there "
    "they this to was were which who will with".split())
SPLIT_RE = re.compile(r"\s+")


def query_terms(query: str) -> List[str]:
    """Whitespace-separated terms, repeats removed, stop words dropped (kept if nothing else is left)."""
    terms = list(dict.fromkeys(t for t in SPLIT_RE.split(query.strip()) if t))
    useful = [t for t in terms if t.lower().strip(".,;:!?()\"'") not in STOP_TERMS]
    return (useful or terms)[:MAX_QUERY_TERMS]


def tsquery_sql(mode: str, query: str) -> Tuple[str, Dict[str, str]]:
    """The tsquery expression and its parameters. The question is only ever passed as a parameter."""
    if mode == "any":  # OR of the terms: more matching terms rank higher
        terms = query_terms(query)
        params = {f"term_{i}": term for i, term in enumerate(terms)}
        return " || ".join(f"plainto_tsquery('simple', %({name})s)" for name in params) or "''::tsquery", params
    function = {"all": "plainto_tsquery", "phrase": "phraseto_tsquery", "websearch": "websearch_to_tsquery"}[mode]
    return f"{function}('simple', %(text)s)", {"text": query.strip()}


def sparse_search(conn, query: str, filters: Optional[SearchFilters], top_k: int, mode: str = "any") -> List[dict]:
    """Best lexical matches first. `score` is the full-text relevance (higher is better, not capped at 1)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    expression, query_params = tsquery_sql(mode, query)
    filter_sql, filter_params = build_filter_sql(filters)
    sql = (
        f"WITH q AS (SELECT {expression} AS tsq) "
        f"SELECT {CHUNK_COLUMNS}, ts_rank_cd(s.content_tsv, q.tsq, {RANK_NORMALISATION}) AS score "
        f"FROM q, document_chunk_search s JOIN document_chunks c ON c.id = s.chunk_id {ACTIVE_VERSION_JOIN} "
        f"WHERE numnode(q.tsq) > 0 AND s.content_tsv @@ q.tsq AND {LIVE_CHUNK}{filter_sql} "
        "ORDER BY score DESC, c.id LIMIT %(k)s"
    )
    rows = conn.execute(sql, {"k": top_k, **live_params(), **query_params, **filter_params}).fetchall()
    return [to_hit(row, score=float(row["score"])) for row in rows]
