from typing import List, Optional

from app.db.connection import db
from app.db.documents_repo import load_pages, replace_blocks, update_page
from app.pipeline.clean_stage import EXCLUDED_STATUSES
from app.pipeline.context import JobContext
from app.pipeline.glyph_codes import SymbolFont, cell_text, decoded_words
from app.pipeline.legacy_tamil import apply_encoding
from app.pipeline.text_quality import assess

FULL_WIDTH_RATIO = 0.6
MARKER_MAX_AREA_RATIO = 0.3
MIN_COLUMN_BLOCKS = 2


def inside(bbox: List[float], outer: List[float]) -> bool:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]


def side_by_side(a: dict, b: dict) -> bool:
    """Do two blocks share (at least half of) the same height, i.e. sit next to each other on the page?"""
    top, bottom = max(a["bbox"][1], b["bbox"][1]), min(a["bbox"][3], b["bbox"][3])
    smaller = min(a["bbox"][3] - a["bbox"][1], b["bbox"][3] - b["bbox"][1])
    return smaller > 0 and bottom - top >= 0.5 * smaller


def has_two_columns(left: List[dict], right: List[dict]) -> bool:
    """Real columns have blocks beside each other. A centred heading above a left-aligned list is not a column:
    it falls on the 'right' of the page centre but never shares a height with the left blocks."""
    paired_left = [a for a in left if any(side_by_side(a, b) for b in right)]
    paired_right = [b for b in right if any(side_by_side(a, b) for a in left)]
    return len(paired_left) >= MIN_COLUMN_BLOCKS and len(paired_right) >= MIN_COLUMN_BLOCKS


def order_blocks(blocks: List[dict], width: float) -> tuple:
    """Reading order: top to bottom, but left column before right column inside two-column bands."""
    ordered, band, used_columns = [], [], False

    def flush() -> None:
        nonlocal used_columns
        left = [b for b in band if (b["bbox"][0] + b["bbox"][2]) / 2 < width / 2]
        right = [b for b in band if b not in left]
        if has_two_columns(left, right):
            used_columns = True
            ordered.extend(sorted(left, key=lambda b: b["bbox"][1]) + sorted(right, key=lambda b: b["bbox"][1]))
        else:
            ordered.extend(sorted(band, key=lambda b: (b["bbox"][1], b["bbox"][0])))
        band.clear()

    for block in sorted(blocks, key=lambda b: b["bbox"][1]):
        if block["bbox"][2] - block["bbox"][0] >= FULL_WIDTH_RATIO * width:
            flush()
            ordered.append(block)
        else:
            band.append(block)
    flush()
    return ordered, used_columns


def tidy_table(rows: List[List[str]]) -> List[List[str]]:
    """Drop empty rows and columns, so a table is not padded with '| | | |' that carries no information."""
    rows = [r for r in rows if any(r)]
    width = max((len(r) for r in rows), default=0)
    padded = [r + [""] * (width - len(r)) for r in rows]
    keep = [c for c in range(width) if any(r[c] for r in padded)]
    return [[r[c] for c in keep] for r in padded]


def table_rows(pdf_page, table, symbols: Optional[SymbolFont]) -> List[List[str]]:
    """Cell texts of a table. With a learned symbol font each cell is rebuilt from the decoded words inside it."""
    if symbols is None:
        return [[(c or "").strip().replace("\n", " ") for c in row] for row in table.extract()]
    words = decoded_words(pdf_page, symbols)
    return [[cell_text(words, cell) if cell else "" for cell in row.cells] for row in table.rows]


def find_pdf_tables(pdf_page, encoding: Optional[str] = None, symbols: Optional[SymbolFont] = None) -> List[dict]:
    """Tables of a native-text page. `encoding` is the old-style Tamil font the page's text was converted from;
    `symbols` is a symbol font learned from the file."""
    tables = []
    try:
        found = pdf_page.find_tables()
    except Exception:
        return tables
    for table in found.tables:
        raw_rows = [r for r in table_rows(pdf_page, table, symbols) if any(r)]
        rows = tidy_table(raw_rows)
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        counts = [len(r) for r in raw_rows]
        modal = max(set(counts), key=counts.count)
        empty = sum(1 for r in raw_rows for c in r if not c) / max(sum(counts), 1)
        text = "\n".join(" | ".join(r) for r in rows)
        if encoding:
            text = apply_encoding(text, encoding)
        unreadable = assess(text).verdict == "garbled"
        tables.append({"kind": "table", "bbox": list(table.bbox), "text": text,
                       "uncertain": counts.count(modal) / len(raw_rows) < 0.8 or empty > 0.5 or unreadable})
    return tables


def page_layout_blocks(page: dict, pdf_page: Optional[object], symbols: Optional[SymbolFont] = None) -> tuple:
    raw = page["raw_blocks"] or {}
    blocks = list(raw.get("blocks", []))
    width = raw.get("width") or 0
    has_boxes = bool(width) and all("bbox" in b for b in blocks)
    layout = "scanned" if page["extraction_method"] == "ocr" else "single_column"
    if pdf_page is not None and page["extraction_method"] == "native_text":
        tables = find_pdf_tables(pdf_page, raw.get("converted_encoding"), symbols)
        blocks = [b for b in blocks if b["kind"] != "text" or not any(inside(b["bbox"], t["bbox"]) for t in tables)] + tables
    if has_boxes and page["extraction_method"] == "native_text":
        blocks, columns = order_blocks(blocks, width)
        layout = "multi_column" if columns else layout
    if any(b["kind"] == "table" for b in blocks):
        layout = "table" if layout == "single_column" else layout
    return blocks, layout, width


def to_block_records(page: dict, blocks: List[dict], width: float) -> tuple:
    excluded = page["ocr_status"] in EXCLUDED_STATUSES
    approved = page["ocr_status"] == "APPROVED"
    height_limit = (page["raw_blocks"] or {}).get("height") or 0
    records, uncertain = [], False
    for block in blocks:
        if block["kind"] == "image":
            small = width and height_limit and (block["bbox"][2] - block["bbox"][0]) * (block["bbox"][3] - block["bbox"][1]) < MARKER_MAX_AREA_RATIO * width * height_limit
            if small:
                records.append({"page_number": page["page_number"], "block_type": "marker", "text": "[image/stamp/signature]"})
            continue
        if block["kind"] == "table":
            flagged = block.get("uncertain", False) and not approved
            uncertain = uncertain or flagged
            block_type = "excluded" if excluded else ("table_review" if flagged else "table")
            records.append({"page_number": page["page_number"], "block_type": block_type, "text": block["text"]})
            continue
        for paragraph in [p.strip() for p in block["text"].split("\n\n") if p.strip()]:
            records.append({"page_number": page["page_number"],
                            "block_type": "excluded" if excluded else "paragraph", "text": paragraph})
    return records, uncertain


def layout(ctx: JobContext) -> None:
    import fitz

    pdf = fitz.open(ctx.normalized_pdf) if ctx.meta["normalized_kind"] == "pdf" else None
    symbols = SymbolFont.from_json(ctx.meta["symbol_font"]) if ctx.meta.get("symbol_font") else None
    all_records, table_reviews = [], 0
    with db() as conn:
        pages = load_pages(conn, ctx.version_id)
    try:
        with db() as conn:
            for page in pages:
                pdf_page = pdf[page["page_number"] - 1] if pdf is not None else None
                blocks, layout_type, width = page_layout_blocks(page, pdf_page, symbols)
                records, uncertain = to_block_records(page, blocks, width)
                for record in records:
                    record["layout_type"] = layout_type
                all_records.extend(records)
                table_status = "TABLE_NEEDS_REVIEW" if uncertain else ("OK" if any(b["kind"] == "table" for b in blocks) else None)
                update_page(conn, ctx.version_id, page["page_number"], layout_type=layout_type, table_status=table_status)
                table_reviews += uncertain
            replace_blocks(conn, ctx.version_id, all_records)
    finally:
        if pdf is not None:
            pdf.close()
    ctx.info("LAYOUT_PROCESSING", f"{len(all_records)} blocks built; {table_reviews} page(s) with uncertain tables")
    if table_reviews:
        ctx.warn("LAYOUT_PROCESSING", f"{table_reviews} page(s) have tables needing review (TABLE_NEEDS_REVIEW)")
