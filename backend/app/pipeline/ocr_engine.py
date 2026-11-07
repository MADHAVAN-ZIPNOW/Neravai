import os
from dataclasses import dataclass
from statistics import median
from typing import List, Optional

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

from app.core.config import settings
from app.pipeline.pdf_lock import PDF_LOCK
from app.pipeline.text_quality import assess

pytesseract.pytesseract.tesseract_cmd = os.environ.get("TESSERACT_CMD", "tesseract")

MAX_RENDER_PIXELS = 4200  # longest side; A4 at 400 dpi is about 4650 px
RETRY_BELOW_CONFIDENCE = 0.70
MIN_TABLE_LINES = 3
TABLE_GAP_FACTOR = 2.5
UNCERTAIN_TABLE_CONFIDENCE = 60.0


@dataclass
class OcrResult:
    text: str
    confidence: float
    blocks: List[dict]
    width: float
    height: float
    dpi: int


def blank_boxes(gray: np.ndarray, boxes: List[List[float]], dpi: int) -> None:
    """Paint photo areas white (boxes are in PDF points) so OCR does not read faces as words."""
    scale = dpi / 72.0
    for left, top, right, bottom in boxes:
        gray[max(int(top * scale), 0):int(bottom * scale) + 1, max(int(left * scale), 0):int(right * scale) + 1] = 255


def render_gray(pdf_path: str, page_number: int, dpi: int, mask_boxes: Optional[List[List[float]]] = None) -> np.ndarray:
    import fitz

    with PDF_LOCK, fitz.open(pdf_path) as document:  # MuPDF is not thread-safe: one thread at a time (see pdf_lock)
        page = document[page_number - 1]
        # Photos become PDF pages as large as their pixel size; never render beyond what OCR can use.
        longest_points = max(page.rect.width, page.rect.height)
        dpi = max(72, min(dpi, int(MAX_RENDER_PIXELS * 72 / longest_points)))
        pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
        gray = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width).copy()
    if mask_boxes:
        blank_boxes(gray, mask_boxes, dpi)
    return gray


def remove_shadows(gray: np.ndarray) -> np.ndarray:
    background = cv2.medianBlur(cv2.dilate(gray, np.ones((7, 7), np.uint8)), 21)
    flattened = 255 - cv2.absdiff(gray, background)
    return cv2.normalize(flattened, None, 0, 255, cv2.NORM_MINMAX)


def estimate_skew(binary: np.ndarray) -> float:
    small = cv2.resize(255 - binary, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-8.0, 8.5, 0.5):
        matrix = cv2.getRotationMatrix2D((small.shape[1] / 2, small.shape[0] / 2), angle, 1.0)
        rotated = cv2.warpAffine(small, matrix, (small.shape[1], small.shape[0]), flags=cv2.INTER_NEAREST)
        score = float(np.var(rotated.sum(axis=1)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def preprocess(gray: np.ndarray, aggressive: bool) -> np.ndarray:
    flattened = remove_shadows(gray)
    denoised = cv2.fastNlMeansDenoising(flattened, None, 10, 7, 21) if aggressive else cv2.medianBlur(flattened, 3)
    contrasted = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(denoised)
    binary = cv2.threshold(contrasted, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    angle = estimate_skew(binary)
    if abs(angle) >= 0.3:
        matrix = cv2.getRotationMatrix2D((binary.shape[1] / 2, binary.shape[0] / 2), angle, 1.0)
        binary = cv2.warpAffine(binary, matrix, (binary.shape[1], binary.shape[0]),
                                flags=cv2.INTER_CUBIC, borderValue=255)
    return binary


def read_lines(data: dict) -> List[dict]:
    lines: dict = {}
    for i, raw in enumerate(data["text"]):
        word = raw.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        line = lines.setdefault(key, {"key": key, "words": []})
        line["words"].append({"text": word, "conf": conf, "x": data["left"][i], "y": data["top"][i],
                              "w": data["width"][i], "h": data["height"][i]})
    return list(lines.values())


def split_cells(words: List[dict]) -> List[List[dict]]:
    heights = [w["h"] for w in words] or [1]
    gap_limit = TABLE_GAP_FACTOR * median(heights)
    cells, current = [], [words[0]]
    for previous, word in zip(words, words[1:]):
        if word["x"] - (previous["x"] + previous["w"]) > gap_limit:
            cells.append(current)
            current = []
        current.append(word)
    cells.append(current)
    return cells


def bbox_of(words: List[dict], scale: float) -> List[float]:
    return [min(w["x"] for w in words) * scale, min(w["y"] for w in words) * scale,
            max(w["x"] + w["w"] for w in words) * scale, max(w["y"] + w["h"] for w in words) * scale]


def table_block(run: List[dict], scale: float) -> dict:
    """Keep row/column order; flag the table uncertain when columns do not line up."""
    rows = [[" ".join(w["text"] for w in cell) for cell in line["cells"]] for line in run]
    counts = [len(r) for r in rows]
    modal = max(set(counts), key=counts.count)
    words = [w for line in run for w in line["words"]]
    low_conf = sum(w["conf"] for w in words) / len(words) < UNCERTAIN_TABLE_CONFIDENCE
    ragged = counts.count(modal) / len(counts) < 0.8
    return {"kind": "table", "text": "\n".join(" | ".join(r) for r in rows),
            "bbox": bbox_of(words, scale), "uncertain": bool(ragged or low_conf)}


def build_blocks(lines: List[dict], scale: float) -> List[dict]:
    for line in lines:
        line["cells"] = split_cells(line["words"])
        line["tabular"] = len(line["cells"]) >= 3
    blocks, paragraph, run, last_key = [], [], [], None

    def flush_paragraph() -> None:
        if paragraph:
            words = [w for ln in paragraph for w in ln["words"]]
            text = "\n".join(" ".join(w["text"] for w in ln["words"]) for ln in paragraph)
            blocks.append({"kind": "text", "text": text, "bbox": bbox_of(words, scale)})
            paragraph.clear()

    def flush_run() -> None:
        if len(run) >= MIN_TABLE_LINES:
            flush_paragraph()
            blocks.append(table_block(run, scale))
        else:
            for ln in run:
                add_line(ln)
        run.clear()

    def add_line(ln: dict) -> None:
        nonlocal last_key
        if paragraph and ln["key"][:2] != last_key:
            flush_paragraph()
        paragraph.append(ln)
        last_key = ln["key"][:2]

    for line in lines:
        if line["tabular"]:
            run.append(line)
            continue
        flush_run()
        add_line(line)
    flush_run()
    flush_paragraph()
    return blocks


def run_tesseract(image: np.ndarray, psm: int, dpi: int, lang: Optional[str] = None) -> OcrResult:
    data = pytesseract.image_to_data(
        image, lang=lang or settings.ocr_languages, config=f"--oem 1 --psm {psm}", output_type=Output.DICT
    )
    lines = read_lines(data)
    scale = 72.0 / dpi
    blocks = build_blocks(lines, scale)
    confs = [w["conf"] for ln in lines for w in ln["words"]]
    text = "\n\n".join(b["text"] for b in blocks)
    return OcrResult(text, (sum(confs) / len(confs) / 100.0) if confs else 0.0, blocks,
                     image.shape[1] * scale, image.shape[0] * scale, dpi)


def readable_rank(result: OcrResult) -> float:
    """Confident gibberish must not beat plain readable text: weigh OCR confidence by the text's own quality."""
    return result.confidence * assess(result.text).score


def is_good_enough(result: OcrResult) -> bool:
    return result.confidence >= RETRY_BELOW_CONFIDENCE and assess(result.text).verdict == "ok"


def ocr_page(pdf_path: str, page_number: int, dpi: int,
             mask_boxes: Optional[List[List[float]]] = None) -> Optional[OcrResult]:
    """OCR one page. Weak results are retried with higher DPI, heavier cleanup and a Tamil-only reading.

    The best attempt is the most readable one (confidence x text quality), so mixed Tamil and English pages
    are not lost to a single OCR setting.
    """
    best: Optional[OcrResult] = None
    boosted = max(dpi, 300) + 100
    attempts = [(dpi, 3, False, None), (boosted, 6, True, None), (boosted, 4, True, "tam")]
    for attempt_dpi, psm, aggressive, lang in attempts:
        try:
            image = preprocess(render_gray(pdf_path, page_number, attempt_dpi, mask_boxes), aggressive)
            result = run_tesseract(image, psm, attempt_dpi, lang)
        except Exception:
            continue
        if best is None or readable_rank(result) > readable_rank(best):
            best = result
        if is_good_enough(best):
            break
    return best
