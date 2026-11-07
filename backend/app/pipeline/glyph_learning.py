"""Learn what the stray symbols of a symbol-font PDF mean (see glyph_codes.py for what that is).

1. Read a sample of affected words with OCR, rendered crisply from the PDF's own vector shapes.
2. Line each word up with its text-layer spelling: the letters the text layer already has right anchor the
   alignment, and whatever OCR shows between them is what the symbol stands for.
3. Vote by the number of DIFFERENT words behind each meaning (one very frequent word must not outvote ten others).
4. Symbols that only ever stand alone (like the rupee sign) have no word to learn from, so their glyph is read.
"""
import re
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from app.pipeline.glyph_codes import (CONSONANT, Box, SymbolFont, decode_word, find_symbol_fonts, is_affected,
                                      is_symbol, page_words, reorder_prefix_vowels, similar)
from app.pipeline.text_quality import is_tamil

MIN_AFFECTED_USES = 25  # fewer affected words than this: not worth treating the file as a symbol-font file
SAMPLE_WORDS = 500  # unique affected words read with OCR
STACK = 40  # word crops stacked into one OCR image
MAX_BLANK_RETRIES = 80  # words whose stacked reading came back blank get one single-word read (most frequent first)
ZOOM = 8
MIN_VOTES = 2  # a symbol's meaning needs this many different words behind it ...
MIN_USES_ALONE = 5  # ... or one word, unopposed, that occurs at least this often
MIN_AGREEMENT = 0.6
MIN_GLYPH_USES = 4  # a symbol this rare is left undecoded rather than guessed
GLYPH_SAMPLES = 12
GLYPH_AGREEMENT = 0.75
GLYPH_MARGIN = 0.5  # points of space kept around a glyph when it is cropped: little, so neighbours stay out
SIGN_LIKE_SHARE = 0.9  # share of a symbol's uses that follow a consonant for it to count as a vowel sign
VOWEL_SIGNS = set("ாிீுூெேைொோௌ")  # ா ி ீ ு ூ ெ ே ை ொ ோ ௌ
CONSONANT_WITH_PULLI = re.compile(f"[{CONSONANT}]்")  # ற் ல் ம் ...
MAX_CODE_SPAN = 4  # a symbol stands for at most this many Tamil characters (ஸ்ரீ is four)
SPAN_COST = {1: 0.4, 2: 0.0, 3: 0.5, 4: 1.0}
MATCH_COST, OTHER_COST = 0.0, 2.0
MAX_COST_PER_ATOM = 0.9

Key = Tuple[str, str]


# ---------------------------------------------------------------- reading with OCR

def render_box(page, box: Box, margin: float = 2.0):
    import cv2
    import fitz
    import numpy as np

    rect = fitz.Rect(box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)
    pix = page.get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), clip=rect, colorspace=fitz.csGRAY)
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    return cv2.copyMakeBorder(image, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)


def tamil_only(text: str) -> str:
    return "".join(c for c in text if is_tamil(c))


def ocr_glyph(image) -> str:
    import pytesseract

    return tamil_only(pytesseract.image_to_string(image, lang="tam", config="--psm 10 --oem 1"))


def ocr_stack(images: list) -> List[str]:
    """Read many word images in ONE Tesseract call by stacking them as separate lines of one picture."""
    import numpy as np
    import pytesseract
    from pytesseract import Output

    gap = 60
    width = max(img.shape[1] for img in images) + 100
    canvas = np.full((sum(img.shape[0] + gap for img in images) + gap, width), 255, dtype=np.uint8)
    spans, top = [], gap
    for img in images:
        canvas[top:top + img.shape[0], 50:50 + img.shape[1]] = img
        spans.append((top, top + img.shape[0]))
        top += img.shape[0] + gap
    data = pytesseract.image_to_data(canvas, lang="tam", config="--psm 6 --oem 1", output_type=Output.DICT)
    lines: Dict[tuple, List[tuple]] = defaultdict(list)
    for i, text in enumerate(data["text"]):
        if text.strip() and float(data["conf"][i]) >= 0:
            lines[(data["block_num"][i], data["par_num"][i], data["line_num"][i])].append(
                (data["left"][i], text.strip(), data["top"][i] + data["height"][i] / 2))
    results = [""] * len(images)
    for words in lines.values():
        middle = sum(w[2] for w in words) / len(words)
        for index, (start, end) in enumerate(spans):
            if start - gap / 2 <= middle <= end + gap / 2:
                results[index] += "".join(w[1] for w in sorted(words))
    return [tamil_only(text) for text in results]


# ---------------------------------------------------------------- lining a word up with its OCR reading

def align(word: str, reading: str) -> Optional[List[Tuple[str, str]]]:
    """Assign each symbol of `word` the stretch of `reading` it stands for. None when they do not fit together."""
    atoms = [(c, is_symbol(c)) for c in reorder_prefix_vowels(word)]
    n, m = len(atoms), len(reading)
    inf = float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    back: Dict[Tuple[int, int], Tuple[int, int]] = {}
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            here = cost[i][j]
            if here == inf:
                continue
            moves = []
            if i < n and j < m and not atoms[i][1]:
                moves.append((i + 1, j + 1, here + (MATCH_COST if atoms[i][0] == reading[j] else OTHER_COST)))
            if i < n and not atoms[i][1]:
                moves.append((i + 1, j, here + OTHER_COST))  # text-layer letter the reading lacks
            if j < m:
                moves.append((i, j + 1, here + 1.5))  # reading character no symbol explains
            if i < n and atoms[i][1]:
                moves.extend((i + 1, j + span, here + SPAN_COST[span]) for span in range(1, MAX_CODE_SPAN + 1) if j + span <= m)
            for ni, nj, new in moves:
                if new < cost[ni][nj]:
                    cost[ni][nj] = new
                    back[(ni, nj)] = (i, j)
    if cost[n][m] == inf or cost[n][m] > MAX_COST_PER_ATOM * n + 1:
        return None
    pairs, i, j = [], n, m
    while (i, j) in back:
        previous_i, previous_j = back[(i, j)]
        if previous_i == i - 1 and atoms[i - 1][1]:
            pairs.append((atoms[i - 1][0], reading[previous_j:j]))
        i, j = previous_i, previous_j
    return pairs[::-1]


# ---------------------------------------------------------------- the steps of learning

def collect_words(pdf, numbers: Sequence[int], fonts: Sequence[str]):
    """Each distinct affected word: how often it occurs, and one place where it can be seen."""
    uses: Counter = Counter()
    where: Dict[Key, Tuple[int, Box]] = {}
    for number in numbers:
        for font, word, box in page_words(pdf[number], fonts):
            if is_affected(word):
                uses[(font, word)] += 1
                where.setdefault((font, word), (number, box))
    return uses, where


def read_single(image) -> str:
    """One word image read on its own (a single text line)."""
    import pytesseract

    return tamil_only(pytesseract.image_to_string(image, lang="tam", config="--psm 7 --oem 1"))


def read_sample(pdf, uses: Counter, where) -> Dict[Key, str]:
    sample = [key for key, _count in uses.most_common(SAMPLE_WORDS)]
    readings: Dict[Key, str] = {}
    for start in range(0, len(sample), STACK):
        batch = sample[start:start + STACK]
        images = [render_box(pdf[where[key][0]], where[key][1]) for key in batch]
        readings.update(zip(batch, ocr_stack(images)))
    # The stacked read can lose a word completely, and it is often the most frequent one (மற்றும் "and" was blank
    # in every copy, so its symbols were never learned and every copy kept an undecoded mark). Read those alone.
    blanks = [key for key in sample if not readings.get(key)][:MAX_BLANK_RETRIES]
    for key in blanks:
        readings[key] = read_single(render_box(pdf[where[key][0]], where[key][1]))
    return readings


def vote(readings: Dict[Key, str], uses: Counter):
    """For every symbol: which meanings the sampled words suggest, counted by different words and by occurrences."""
    words: Dict[Key, Counter] = defaultdict(Counter)
    times: Dict[Key, Counter] = defaultdict(Counter)
    for (font, word), reading in readings.items():
        for symbol, meaning in (align(word, reading) if reading else None) or []:
            words[(font, symbol)][meaning] += 1
            times[(font, symbol)][meaning] += uses[(font, word)]
    return words, times


def choose(words: Dict[Key, Counter], times: Dict[Key, Counter]):
    mapping, evidence = {}, {}
    for key, counter in words.items():
        if not counter:
            continue  # nothing usable was learned about this symbol: it stays undecoded
        best = max(counter, key=lambda meaning: (counter[meaning], times[key][meaning]))
        evidence[key] = [(m, counter[m], times[key][m]) for m, _n in counter.most_common(4)]
        share = counter[best] / sum(counter.values())
        backed = counter[best] >= MIN_VOTES or (share == 1.0 and times[key][best] >= MIN_USES_ALONE)
        if share >= MIN_AGREEMENT and backed:
            mapping[key] = best
    return mapping, evidence


def collect_symbols(pdf, numbers: Sequence[int], fonts: Sequence[str]):
    """Every symbol character of the Tamil fonts: how often it occurs, where, and how often a consonant precedes it."""
    uses: Counter = Counter()
    after_consonant: Counter = Counter()
    places: Dict[Key, List[Tuple[int, Box]]] = defaultdict(list)
    for number in numbers:
        for block in pdf[number].get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    if span["font"] not in fonts:
                        continue
                    previous = ""
                    for char in span["chars"]:
                        key = (span["font"], char["c"])
                        if is_symbol(char["c"]):
                            uses[key] += 1
                            after_consonant[key] += bool(re.fullmatch(f"[{CONSONANT}]", previous))
                            places[key].append((number, char["bbox"]))
                        previous = char["c"]
    return uses, places, after_consonant


def sign_like(key: Key, uses: Counter, after_consonant: Counter) -> bool:
    """A symbol that (almost) only ever follows a consonant is a vowel sign, not a letter of its own."""
    return uses[key] >= MIN_GLYPH_USES and after_consonant[key] / uses[key] >= SIGN_LIKE_SHARE


def fits_a_sign_like_symbol(meaning: str) -> bool:
    """A vowel sign, or a consonant with its dot (ற், ல், ம்): that also follows a consonant, as in மற்றும்."""
    return meaning in VOWEL_SIGNS or bool(CONSONANT_WITH_PULLI.fullmatch(meaning))


def restrict_to_signs(words: Dict[Key, Counter], signs: Sequence[Key]) -> None:
    """For sign-like symbols only signs are possible meanings: OCR noise about plain letters is dropped.

    A consonant with its dot is kept: it is written right after a consonant too, so a symbol that always follows
    one (the ற் of மற்றும்) looks like a vowel sign, and dropping its meaning left it undecoded in every copy.
    """
    for key in signs:
        if key in words:
            for meaning in [m for m in words[key] if not fits_a_sign_like_symbol(m)]:
                del words[key][meaning]


def read_glyph_votes(pdf, key: Key, places) -> Counter:
    """What the glyph reads as, over its largest instances. A reading counts for every shorter reading it extends:
    a crop that catches a bit of the neighbouring glyph ('ரூப') still supports the true meaning ('ரூ')."""
    largest = sorted(places[key], key=lambda p: -((p[1][2] - p[1][0]) * (p[1][3] - p[1][1])))[:GLYPH_SAMPLES]
    readings = [ocr_glyph(render_box(pdf[number], box, margin=GLYPH_MARGIN)) for number, box in largest]
    votes: Counter = Counter()
    for candidate in {r for r in readings if r}:
        votes[candidate] = sum(1 for r in readings if r.startswith(candidate))
    votes["_total"] = len(readings)
    return votes


def read_glyphs(pdf, uses: Counter, places, known: Dict[Key, str]) -> Dict[Key, str]:
    """Meaning of symbols that no sampled word explains, from reading the glyph itself, many times over."""
    found: Dict[Key, str] = {}
    for key, count in uses.items():
        if key in known or count < MIN_GLYPH_USES:
            continue
        votes = read_glyph_votes(pdf, key, places)
        total = votes.pop("_total")
        if votes:
            text, supporters = max(votes.items(), key=lambda item: (item[1], -len(item[0])))
            if supporters / total >= GLYPH_AGREEMENT:
                found[key] = text
    return found


def measure(learned: SymbolFont, readings: Dict[Key, str], symbol_uses: Counter) -> None:
    compared = [(font, word, reading) for (font, word), reading in readings.items() if reading]
    agree = sum(similar(decode_word(font, word, learned), reading) for font, word, reading in compared)
    learned.agreement = agree / len(compared) if compared else 0.0
    total = sum(symbol_uses.values())
    learned.coverage = sum(n for key, n in symbol_uses.items() if key in learned.mapping) / total if total else 0.0
    learned.unresolved = {symbol: n for (font, symbol), n in symbol_uses.items() if (font, symbol) not in learned.mapping}


def learn_symbol_font(pdf, pages: Optional[Sequence[int]] = None) -> Optional[SymbolFont]:
    """Learn what the stray symbols of this PDF mean. None when the file does not look like a symbol-font file."""
    numbers = list(pages) if pages is not None else list(range(pdf.page_count))
    fonts = sorted({font for n in numbers[:5] for font in find_symbol_fonts(pdf[n])})
    if not fonts:
        return None
    uses, where = collect_words(pdf, numbers, fonts)
    if sum(uses.values()) < MIN_AFFECTED_USES:
        return None
    readings = read_sample(pdf, uses, where)
    symbol_uses, places, after_consonant = collect_symbols(pdf, numbers, fonts)
    words, times = vote(readings, uses)
    restrict_to_signs(words, [key for key in symbol_uses if sign_like(key, symbol_uses, after_consonant)])
    learned = SymbolFont(fonts=fonts)
    learned.mapping, learned.evidence = choose(words, times)
    learned.mapping.update(read_glyphs(pdf, symbol_uses, places, learned.mapping))
    measure(learned, readings, symbol_uses)
    return learned
