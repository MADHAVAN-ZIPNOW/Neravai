import hashlib
import re
from dataclasses import dataclass
from typing import Callable, List, Optional

ABBREVIATIONS = (
    r"Mr|Mrs|Ms|Dr|Smt|Thiru|Tmt|Sri|Shri|No|Nos|Sec|Secs|Art|Vs|v|Crl|Cri|Rs|Ltd|Co|Hon|Adv|"
    r"Dt|St|Ex|Para|Paras|etc|viz|Inc|Pvt|W\.P|O\.S|C\.S|M\.P|S\.A|A\.S|i\.e|e\.g|Cr|Dy|Insp"
)
PROTECT_RE = re.compile(rf"\b(?:{ABBREVIATIONS})\.|\b[A-Z]\.(?=\s?[A-Z])|(?<=\d)\.(?=\d)")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+(?=\S)")
DOT_PLACEHOLDER = "\u0001"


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


@dataclass
class Piece:
    text: str
    tokens: int
    page: int
    para: Optional[str]
    separator: str
    is_table: bool
    overlap: bool = False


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


def explode_unit(unit: Unit, piece_limit: int, count: Callable[[str], int]) -> List[Piece]:
    if unit.is_table:
        rows = [r for r in unit.text.split("\n") if r.strip()]
        header = rows[0] if rows else ""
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
        return [Piece(g, count(g), unit.page, unit.para, "\n\n" if i == 0 else "\n", True)
                for i, g in enumerate(groups)]
    sentences = split_sentences(unit.text) or [unit.text]
    pieces = []
    for sentence in sentences:
        parts = [sentence] if count(sentence) <= piece_limit else hard_split(sentence, piece_limit, count)
        for part in parts:
            separator = "\n\n" if not pieces else " "
            pieces.append(Piece(part, count(part), unit.page, unit.para, separator, False))
    return pieces


def overlap_tail(pieces: List[Piece], limit: int) -> List[Piece]:
    tail, total = [], 0
    for piece in reversed(pieces):
        if piece.is_table or total + piece.tokens > limit:
            break
        tail.append(piece)
        total += piece.tokens
    return [Piece(p.text, p.tokens, p.page, p.para, p.separator, p.is_table, overlap=True)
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
            current = overlap_tail(current, limits.overlap_max)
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
        "end_page": max(p.page for p in pieces),
        "section_title": section_title,
        "paragraph_numbers": numbers,
        "content": content,
        "token_count": count(content),
        "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }
