import os

from app.core.config import settings
from app.db.chunks_repo import live_tag, load_chunks, replace_chunks, staging_tag
from app.db.connection import db
from app.db.documents_repo import first_page_texts, get_version, load_blocks
from app.db.jobs_repo import add_error
from app.pipeline.case_metadata import extract_document_facts
from app.pipeline.chunker import (ChunkLimits, Unit, chunk_section, continues_sentence, find_table_header,
                                  to_chunk_dict)
from app.pipeline.context import JobContext
from app.pipeline.text_quality import assess
from app.pipeline.tokens import count_tokens

CONTENT_TYPES = ("paragraph", "heading", "table")


def limits() -> ChunkLimits:
    return ChunkLimits(settings.chunk_min_tokens, settings.chunk_target_min, settings.chunk_target_max,
                       settings.chunk_max_tokens, settings.overlap_max_tokens)


def chunk_tag(ctx: JobContext) -> str:
    return ctx.meta.get("chunk_tag") or live_tag()


def joins_previous_page(units: list, block: dict) -> bool:
    """Is this block the second half of the paragraph that ended the previous page mid-sentence?"""
    if not units or units[-1].is_table or block["block_type"] != "paragraph" or block["paragraph_number"] is not None:
        return False
    previous = units[-1]
    next_page = (previous.end_page or previous.page) + 1
    return block["page_number"] == next_page and continues_sentence(previous.text, block["text"])


def split_sections(blocks: list) -> list:
    sections, current_key, units = [], None, []
    table_header = None  # the last table's column names, handed to a table that continues on the next page
    for block in blocks:
        if block["block_type"] not in CONTENT_TYPES:
            continue
        key = (block["section_kind"], block["section_title"])
        if key != current_key and units:
            sections.append((current_key[1], units))
            units, table_header = [], None
        current_key = key
        is_table = block["block_type"] == "table"
        if joins_previous_page(units, block):  # a sentence that crossed a page break stays in one piece
            units[-1].text = f"{units[-1].text} {block['text']}"
            units[-1].end_page = block["page_number"]
            continue
        units.append(Unit(block["text"], block["page_number"], block["paragraph_number"],
                          is_table=is_table, table_header=table_header if is_table else None))
        if is_table:
            table_header = find_table_header(block["text"]) or table_header
    if units:
        sections.append((current_key[1], units))
    return sections


def case_facts(ctx: JobContext) -> dict:
    """Case number, court, petition title, parties, date and folder levels, stored on every chunk of the document."""
    rel_path = (ctx.meta.get("rel_path") or "").replace("\\", "/")
    with db() as conn:
        pages = first_page_texts(conn, ctx.version_id)
    return extract_document_facts(pages, os.path.basename(rel_path), os.path.dirname(rel_path))


def chunk(ctx: JobContext) -> None:
    with db() as conn:
        version = get_version(conn, ctx.version_id)
        blocks = load_blocks(conn, ctx.version_id)
    # Re-running an already-live version stages the new chunks; the live ones stay searchable.
    ctx.meta["chunk_tag"] = staging_tag(ctx.job_id) if version["version_status"] == "ACTIVE" else live_tag()
    ctx.save_meta()
    chunks = []
    for title, units in split_sections(blocks):
        for pieces in chunk_section(units, count_tokens, limits()):
            chunks.append(to_chunk_dict(pieces, title, count_tokens))
    for index, item in enumerate(chunks):
        item["chunk_index"] = index
    with db() as conn:
        replace_chunks(conn, ctx.document_id, ctx.version_id, chunks, chunk_tag(ctx), case_facts(ctx))
    ctx.info("CHUNKING", f"{len(chunks)} chunks created")


def chunk_quality(ctx: JobContext) -> None:
    tag = chunk_tag(ctx)
    with db() as conn:
        rows = load_chunks(conn, ctx.version_id, tag)
    seen, valid, unreadable, empty, duplicates = set(), [], [], 0, 0
    for row in rows:
        quality = assess(row["content"])
        if sum(c.isalnum() for c in row["content"]) < 5:
            empty += 1
        elif row["content_hash"] in seen:
            duplicates += 1
        elif quality.verdict == "garbled":
            unreadable.append((row, quality))  # unreadable text must never reach the vector DB
        else:
            seen.add(row["content_hash"])
            valid.append({**dict(row), "text_quality": quality.as_dict()})
    for index, item in enumerate(valid):
        item["chunk_index"] = index
    short = sum(1 for c in valid if c["token_count"] < settings.chunk_min_tokens)
    oversize = sum(1 for c in valid if c["token_count"] > settings.chunk_max_tokens)
    doubtful = sum(1 for c in valid if c["text_quality"]["verdict"] == "suspect")
    facts = case_facts(ctx)
    with db() as conn:
        replace_chunks(conn, ctx.document_id, ctx.version_id, valid, tag, facts)
        for row, quality in unreadable:
            add_error(conn, ctx.job_id, ctx.version_id, "CHUNK_QUALITY", "UNREADABLE_TEXT",
                      f"chunk dropped, not indexed: {'; '.join(quality.reasons)}", row["start_page"])
    ctx.info("CHUNK_QUALITY", f"{len(valid)} chunks kept; dropped {empty} empty, {duplicates} duplicate, "
                              f"{len(unreadable)} unreadable; {short} shorter than {settings.chunk_min_tokens} tokens")
    if unreadable:
        ctx.warn("CHUNK_QUALITY", f"{len(unreadable)} chunk(s) had unreadable text and were not indexed")
    if doubtful:
        ctx.warn("CHUNK_QUALITY", f"{doubtful} chunk(s) kept but their text looks doubtful")
    if oversize:
        ctx.warn("CHUNK_QUALITY", f"{oversize} chunk(s) exceed the {settings.chunk_max_tokens}-token limit")
    if not valid:
        ctx.warn("CHUNK_QUALITY", "no indexable text (pages empty or awaiting review)")
