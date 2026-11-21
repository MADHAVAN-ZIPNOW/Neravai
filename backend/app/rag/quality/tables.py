"""Table-aware context (OFF by default: RAG_QUALITY_TABLE_CONTEXT_ENABLED).

Ingestion stores a table as one line per row with cells separated by " | ", and repeats the header row on every piece of a split table.
Here the structure is recovered with ingestion's own header rule (chunker.find_table_header) and rendered for the model:

    [TABLE: SCHEDULE OF PROPERTY, page 6. 4 columns, 4 rows.]
    Survey No | Extent (Acres) | Owner | Village        <- the header line, verbatim
    78 | 4.50 | Rajan | Cuddalore                      <- every row, verbatim, one per line
    [Rows below do not line up with the columns; read each one only as written.]

Every document line is kept exactly as written, so a quote is always original text; the bracketed lines are notes from the code (never document
text, and they can never pass the exact-quote check). Nothing is invented: no label, no unit, no relationship. A table larger than
RAG_QUALITY_TABLE_MAX_ROWS keeps its header, the rows that match the question and the total rows, and says how many it shows. A table whose
header cannot be recovered is not presented as a table.
"""
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence

from app.pipeline.chunker import NUMERIC_CELL_RE, find_table_header
from app.rag.query.terms import content_terms, coverage
from app.rag.verification.text import number_runs

TOTAL_ROW = re.compile(r"^\s*(total|grand total|sub[- ]?total|மொத்தம்)\b", re.I)
MIN_CONSISTENT = 0.8  # share of rows whose cell count matches the header for the structure to be trusted


@dataclass(frozen=True)
class ParsedTable:
    header: str
    columns: int
    rows: List[str]  # verbatim lines with the same number of cells as the header
    ragged: List[str]  # verbatim lines whose cells do not line up with the header
    before: List[str]  # verbatim non-table lines above the table (a title or note)


def cells(line: str) -> List[str]:
    return [c.strip() for c in line.split("|")]


def parse_table(text: str) -> Optional[ParsedTable]:
    """The table's structure, or None when it is not a table or its header cannot be trusted."""
    lines = [line.rstrip() for line in text.split("\n") if line.strip()]
    table_lines = [line for line in lines if "|" in line]
    header = find_table_header("\n".join(table_lines))
    if len(table_lines) < 2 or header is None:
        return None
    width = len(cells(header))
    body = table_lines[table_lines.index(header) + 1:]
    rows = [line for line in body if len(cells(line)) == width]
    ragged = [line for line in body if len(cells(line)) != width]
    if not body or len(rows) / len(body) < MIN_CONSISTENT or all(NUMERIC_CELL_RE.match(c) for c in cells(header) if c):
        return None
    before = [line for line in lines[:lines.index(header)] if "|" not in line]
    return ParsedTable(header=header, columns=width, rows=rows, ragged=ragged, before=before)


def select_rows(rows: Sequence[str], question: str, limit: int) -> List[str]:
    """For an oversized table: the rows that match the question (its words or numbers) and the total rows, in table order."""
    terms, numbers = content_terms(question), number_runs(question)
    totals = [r for r in rows if TOTAL_ROW.match(r)]
    others = [r for r in rows if r not in totals]
    room = max(1, limit - len(totals))
    matched = [r for r in others if (numbers and numbers & number_runs(r)) or (terms and coverage(terms, r) > 0)]
    chosen = set((matched or others)[:room]) | set(totals[:limit])  # no match: the first rows; totals always
    return [r for r in rows if r in chosen]


def render_table(table: ParsedTable, question: str, limit: int, section: Optional[str], page: int) -> str:
    shown = table.rows if len(table.rows) <= limit else select_rows(table.rows, question, limit)
    title = f"{section}, page {page}" if section else f"page {page}"
    note = f" Showing {len(shown)} of {len(table.rows)} rows: those matching the question, and totals." if len(shown) < len(table.rows) else ""
    lines = [f"[TABLE: {title}. {table.columns} columns, {len(table.rows)} rows.{note}]"] + table.before + [table.header] + shown
    if table.ragged:
        lines += ["[Rows below do not line up with the columns; read each one only as written.]"] + table.ragged
    return "\n".join(lines)


def render_unrecovered(text: str) -> str:
    return "[TEXT FROM A TABLE WHOSE COLUMNS COULD NOT BE RECOVERED: do not combine values from different lines.]\n" + text
