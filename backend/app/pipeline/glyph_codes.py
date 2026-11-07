"""Decode PDFs whose Tamil font hides syllables behind stray symbols.

Some web pages printed to PDF use an old 8-bit Tamil font. Its plain letters reach the text layer as real Tamil,
but its composite glyphs (த், ரி, பு, ...) arrive as symbols such as { ¾ © or even ASCII letters. What each symbol
means differs from font to font and there is no table for it, so it is LEARNED from the file (glyph_learning.py)
and applied here, exactly, to every occurrence. Only characters of the Tamil fonts are touched, so English stays
as it is.
"""
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Tuple

from app.pipeline.text_quality import UNDECODED_MARK, is_tamil

LITERAL = set(".,:;()-/%|'\"")
TAMIL_FONT_SHARE = 0.2  # a font is a Tamil font when this share of its characters are real Tamil letters
CONSONANT = "\u0B95-\u0BB9"
PREFIX_SIGNS = "\u0BC6\u0BC7\u0BC8"  # ெ ே ை are written BEFORE their consonant in old fonts, AFTER it in Unicode

Box = Tuple[float, float, float, float]
Mapping = Dict[Tuple[str, str], str]  # (font, symbol) -> Tamil text


def is_symbol(char: str) -> bool:
    # isdecimal, not isdigit: superscripts such as ² are symbols of the old font, not digits
    return not (is_tamil(char) or char.isspace() or char.isdecimal() or char in LITERAL)


def reorder_prefix_vowels(text: str) -> str:
    """Put ெ ே ை after their consonant, and join ெ+C+ா into ொ and ே+C+ா into ோ (Unicode order)."""
    text = re.sub(f"\u0BC6([{CONSONANT}])\u0BBE", "\\1\u0BCA", text)
    text = re.sub(f"\u0BC7([{CONSONANT}])\u0BBE", "\\1\u0BCB", text)
    return re.sub(f"([{PREFIX_SIGNS}])([{CONSONANT}])", "\\2\\1", text)


@dataclass
class SymbolFont:
    """What was learned about one document's symbol font."""
    fonts: List[str] = field(default_factory=list)
    mapping: Mapping = field(default_factory=dict)
    agreement: float = 0.0  # share of sampled words whose decoded form matches the OCR reading
    coverage: float = 0.0  # share of all symbol uses that have a learned meaning
    unresolved: Dict[str, int] = field(default_factory=dict)  # symbols without a meaning -> how often they occur
    # What backed each symbol: (meaning, different words, total uses). For explaining a result; not saved.
    evidence: Dict[Tuple[str, str], List[Tuple[str, int, int]]] = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"fonts": self.fonts, "agreement": round(self.agreement, 3), "coverage": round(self.coverage, 3),
                "unresolved": self.unresolved,
                "mapping": {f"{font}|{symbol}": text for (font, symbol), text in self.mapping.items()}}

    @staticmethod
    def from_json(data: dict) -> "SymbolFont":
        mapping = {tuple(key.split("|", 1)): text for key, text in data["mapping"].items()}
        return SymbolFont(data["fonts"], mapping, data.get("agreement", 0.0), data.get("coverage", 0.0),
                          data.get("unresolved", {}))


def decode_chars(font: str, chars: Sequence[str], learned: SymbolFont) -> str:
    """Decode the characters of one span. Only characters of a symbol font are touched, so English is safe."""
    if font not in learned.fonts:
        return "".join(chars)
    # A symbol without a learned meaning becomes a visible mark: leaving it would let the cleaning step delete it
    # silently and change the word.
    return "".join(learned.mapping.get((font, c), UNDECODED_MARK) if is_symbol(c) else c for c in chars)


def decode_word(font: str, word: str, learned: SymbolFont) -> str:
    return reorder_prefix_vowels(decode_chars(font, list(word), learned))


def similar(a: str, b: str) -> bool:
    """Close enough to count as the same word (OCR is allowed a small slip)."""
    a, b = "".join(c for c in a if is_tamil(c)), "".join(c for c in b if is_tamil(c))
    return bool(a and b) and SequenceMatcher(None, a, b).ratio() >= 0.8


# ---------------------------------------------------------------- reading a page's characters

def find_symbol_fonts(page) -> List[str]:
    """Fonts of this page in which real Tamil letters appear in large numbers."""
    tamil: Dict[str, int] = {}
    total: Dict[str, int] = {}
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for char in span["chars"]:
                    total[span["font"]] = total.get(span["font"], 0) + 1
                    tamil[span["font"]] = tamil.get(span["font"], 0) + is_tamil(char["c"])
    return [font for font, count in total.items() if tamil.get(font, 0) / count >= TAMIL_FONT_SHARE]


def union(boxes: Sequence[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def page_words(page, fonts: Optional[Sequence[str]] = None) -> List[Tuple[str, str, Box]]:
    """(font, word, box) for the words of the given fonts (all fonts when None), as the text layer spells them."""
    words = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if fonts is not None and span["font"] not in fonts:
                    continue
                current, boxes = "", []
                for char in span["chars"] + [{"c": " ", "bbox": (0, 0, 0, 0)}]:
                    if char["c"].isspace():
                        if current:
                            words.append((span["font"], current, union(boxes)))
                        current, boxes = "", []
                    else:
                        current += char["c"]
                        boxes.append(char["bbox"])
    return words


def is_affected(word: str) -> bool:
    return any(is_tamil(c) for c in word) and any(is_symbol(c) for c in word)


# ---------------------------------------------------------------- using what was learned

def decoded_words(page, learned: SymbolFont) -> List[Tuple[Box, str]]:
    """Every word of the page with its box and its decoded text (English words are left exactly as they are)."""
    return [(box, decode_word(font, word, learned)) for font, word, box in page_words(page)]


def decoded_blocks(page, learned: SymbolFont) -> List[dict]:
    """The page's blocks like get_text('blocks') gives them, but with the symbol font decoded."""
    blocks = []
    for block in page.get_text("rawdict")["blocks"]:
        if block.get("type") == 1:
            blocks.append({"kind": "image", "bbox": list(block["bbox"]), "text": ""})
            continue
        lines = []
        for line in block.get("lines", []):
            spans = [decode_chars(span["font"], [c["c"] for c in span["chars"]], learned) for span in line["spans"]]
            lines.append(reorder_prefix_vowels("".join(spans)).strip())
        text = "\n".join(line for line in lines if line)
        if text:
            blocks.append({"kind": "text", "bbox": list(block["bbox"]), "text": text})
    return blocks


def cell_text(words: Sequence[Tuple[Box, str]], cell: Box) -> str:
    """The decoded words whose centre lies inside a table cell, in reading order."""
    inside = [(box, text) for box, text in words
              if cell[0] <= (box[0] + box[2]) / 2 <= cell[2] and cell[1] <= (box[1] + box[3]) / 2 <= cell[3]]
    inside.sort(key=lambda item: (round((item[0][1] + item[0][3]) / 2 / 3), item[0][0]))
    return " ".join(text for _box, text in inside)
