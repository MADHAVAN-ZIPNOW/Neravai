import hashlib
import re
from dataclasses import dataclass
from typing import Callable, List, Optional

from app.pipeline.text_clean import TERMINATORS

ABBREVIATIONS = (
    r"Mr|Mrs|Ms|Dr|Smt|Thiru|Tmt|Sri|Shri|No|Nos|Sec|Secs|Art|Vs|v|Crl|Cri|Rs|Ltd|Co|Hon|Adv|"
    r"Dt|St|Ex|Para|Paras|etc|viz|Inc|Pvt|W\.P|O\.S|C\.S|M\.P|S\.A|A\.S|i\.e|e\.g|Cr|Dy|Insp"
)
PROTECT_RE = re.compile(rf"\b(?:{ABBREVIATIONS})\.|\b[A-Z]\.(?=\s?[A-Z])|(?<=\d)\.(?=\d)")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+(?=\S)")
DOT_PLACEHOLDER = "\u0001"
NUMERIC_CELL_RE = re.compile(r"^[\d\s.,/:\-–%()]+$")


@dataclass
class ChunkLimits:
    min_tokens: int = 100
    target_min: int = 400
    target_max: int = 480
    max_tokens: int = 500
    overlap_max: int = 100


@dataclass
class Unit:
    text: str
    page: int
    para: Optional[str] = None
    is_table: bool = False
    table_header: Optional[str] = None  # column header carried over from the same table on the previous page
    end_page: Optional[int] = None  # last page, when a sentence continued onto the next page was joined in


@dataclass
class Piece:
    text: str
    tokens: int
    page: int
    para: Optional[str]
    separator: str
    is_table: bool
    overlap: bool = False
    end_page: int = 0  # 0 means the same page as `page`


def continues_sentence(previous: str, current: str) -> bool:
    """True when `current` is the second half of the sentence `previous` left unfinished (a page break in between).

    The signs: the earlier text stops without an end mark, and the next one starts in lowercase.
    """
    first_letter = next((c for c in current if c.isalpha()), "")
    return bool(first_letter) and first_letter.isascii() and first_letter.islower() \
        and not previous.rstrip().endswith(TERMINATORS)


def split_sentences(text: str) -> List[str]:
    protected = PROTECT_RE.sub(lambda m: m.group(0).replace(".", DOT_PLACEHOLDER), text)
    parts = SENTENCE_SPLIT_RE.split(protected)
    return [p.replace(DOT_PLACEHOLDER, ".").strip() for p in parts if p.strip()]


def hard_split(text: str, limit: int, count: Callable[[str], int]) -> List[str]:
    """Split an over-long run of text at whitespace so each part fits the token limit."""
    pieces, current = [], ""
    for word in text.split(" "):
        candidate = f"{current} {word}".strip()
        if current and count(candidate) > limit:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def find_table_header(table_text: str) -> Optional[str]:
    """The row that names the columns: among the top rows, the first with 2+ filled cells that are mostly words."""
    for row in table_text.split("\n")[:4]:
        cells = [c.strip() for c in row.split("|") if c.strip()]
        words = [c for c in cells if not NUMERIC_CELL_RE.match(c)]
        if len(cells) >= 2 and len(words) * 2 >= len(cells):
            return row
    return None


def explode_unit(unit: Unit, piece_limit: int, count: Callable[[str], int]) -> List[Piece]:
    if unit.is_table:
        rows = [r for r in unit.text.split("\n") if r.strip()]
        own_header = find_table_header(unit.text)
        header = own_header or unit.table_header or (rows[0] if rows else "")
        if unit.table_header and own_header is None:
            rows = [unit.table_header] + rows  # a continuation page: put the column names back on top
        groups, current = [], []
        for row in rows:
            trial = "\n".join(current + [row])
            if current and count(trial) > piece_limit:
                groups.append("\n".join(current))
                current = [header, row] if row != header else [row]
            else:
                current.append(row)
        if current:
            groups.append("\n".join(current))
        return [Piece(g, count(g), unit.page, unit.para, "\n\n" if i == 0 else "\n", True, end_page=unit.end_page or 0)
                for i, g in enumerate(groups)]
    sentences = split_sentences(unit.text) or [unit.text]
    pieces = []
    for sentence in sentences:
        parts = [sentence] if count(sentence) <= piece_limit else hard_split(sentence, piece_limit, count)
        for part in parts:
            separator = "\n\n" if not pieces else " "
            pieces.append(Piece(part, count(part), unit.page, unit.para, separator, False,
                                end_page=unit.end_page or 0))
    return pieces


def last_words(piece: Piece, limit: int, count: Callable[[str], int]) -> Piece:
    """The longest run of words at the END of a piece that still fits `limit` tokens (the piece itself is too long)."""
    words = piece.text.split(" ")
    low, high = 0, len(words)  # smallest start index whose tail fits; counting more words never counts fewer tokens
    while low < high:
        middle = (low + high) // 2
        if count(" ".join(words[middle:])) <= limit:
            high = middle
        else:
            low = middle + 1
    tail = " ".join(words[low:])
    return Piece(tail, count(tail), piece.page, piece.para, piece.separator, False, overlap=True,
                 end_page=piece.end_page)


def overlap_tail(pieces: List[Piece], limit: int, count: Callable[[str], int]) -> List[Piece]:
    """What the next chunk repeats from the end of this one: whole sentences while they fit the limit.

    A last sentence longer than the limit would repeat nothing at all, so its last words are repeated instead:
    every chunk still starts with a little of the one before it. Tables are never repeated.
    """
    tail, total = [], 0
    for piece in reversed(pieces):
        if piece.is_table or total + piece.tokens > limit:
            break
        tail.append(piece)
        total += piece.tokens
    if not tail and pieces and not pieces[-1].is_table and pieces[-1].tokens > limit:
        return [last_words(pieces[-1], limit, count)]
    return [Piece(p.text, p.tokens, p.page, p.para, p.separator, p.is_table, overlap=True, end_page=p.end_page)
            for p in reversed(tail)]


def assemble(pieces: List[Piece]) -> str:
    text = ""
    for index, piece in enumerate(pieces):
        text += (piece.separator if index else "") + piece.text
    return text


def chunk_section(units: List[Unit], count: Callable[[str], int], limits: ChunkLimits) -> List[List[Piece]]:
    piece_limit = limits.max_tokens - limits.overlap_max
    pieces: List[Piece] = []
    for unit in units:
        pieces.extend(explode_unit(unit, piece_limit, count))
    chunks: List[List[Piece]] = []
    current: List[Piece] = []
    tokens = 0
    for piece in pieces:
        too_big = tokens + piece.tokens > limits.max_tokens
        soft_full = tokens >= limits.target_min and tokens + piece.tokens > limits.target_max
        if any(not p.overlap for p in current) and (too_big or soft_full):
            chunks.append(current)
            current = overlap_tail(current, limits.overlap_max, count)
            tokens = sum(p.tokens for p in current)
        current.append(piece)
        tokens += piece.tokens
    if any(not p.overlap for p in current):
        chunks.append(current)
    return merge_tiny_tail(chunks, limits)


def merge_tiny_tail(chunks: List[List[Piece]], limits: ChunkLimits) -> List[List[Piece]]:
    if len(chunks) < 2:
        return chunks
    last_fresh = [p for p in chunks[-1] if not p.overlap]
    if sum(p.tokens for p in last_fresh) >= limits.min_tokens:
        return chunks
    if sum(p.tokens for p in chunks[-2]) + sum(p.tokens for p in last_fresh) <= limits.max_tokens:
        chunks[-2].extend(last_fresh)
        return chunks[:-1]
    return chunks


def to_chunk_dict(pieces: List[Piece], section_title: Optional[str],
                  count: Callable[[str], int]) -> dict:
    content = assemble(pieces)
    numbers = []
    for piece in pieces:
        if piece.para and piece.para not in numbers:
            numbers.append(piece.para)
    return {
        "start_page": min(p.page for p in pieces),
        "end_page": max(p.end_page or p.page for p in pieces),
        "section_title": section_title,
        "paragraph_numbers": numbers,
        "content": content,
        "token_count": count(content),
        "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }
