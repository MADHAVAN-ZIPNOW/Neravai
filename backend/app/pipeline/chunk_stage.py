from app.core.config import settings
from app.db.chunks_repo import live_tag, load_chunks, replace_chunks, staging_tag
from app.db.connection import db
from app.db.documents_repo import get_version, load_blocks
from app.pipeline.chunker import ChunkLimits, Unit, chunk_section, to_chunk_dict
from app.pipeline.context import JobContext
from app.pipeline.tokens import count_tokens

CONTENT_TYPES = ("paragraph", "heading", "table")


def limits() -> ChunkLimits:
    return ChunkLimits(settings.chunk_min_tokens, settings.chunk_target_min, settings.chunk_target_max,
                       settings.chunk_max_tokens, settings.overlap_max_tokens)


def chunk_tag(ctx: JobContext) -> str:
    return ctx.meta.get("chunk_tag") or live_tag()


def split_sections(blocks: list) -> list:
    sections, current_key, units = [], None, []
    for block in blocks:
        if block["block_type"] not in CONTENT_TYPES:
            continue
        key = (block["section_kind"], block["section_title"])
        if key != current_key and units:
            sections.append((current_key[1], units))
            units = []
        current_key = key
        units.append(Unit(block["text"], block["page_number"], block["paragraph_number"],
                          is_table=block["block_type"] == "table"))
    if units:
        sections.append((current_key[1], units))
    return sections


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
        replace_chunks(conn, ctx.document_id, ctx.version_id, chunks, chunk_tag(ctx))
    ctx.info("CHUNKING", f"{len(chunks)} chunks created")


def chunk_quality(ctx: JobContext) -> None:
    tag = chunk_tag(ctx)
    with db() as conn:
        rows = load_chunks(conn, ctx.version_id, tag)
    seen, valid, empty, duplicates = set(), [], 0, 0
    for row in rows:
        if sum(c.isalnum() for c in row["content"]) < 5:
            empty += 1
        elif row["content_hash"] in seen:
            duplicates += 1
        else:
            seen.add(row["content_hash"])
            valid.append(dict(row))
    for index, item in enumerate(valid):
        item["chunk_index"] = index
    short = sum(1 for c in valid if c["token_count"] < settings.chunk_min_tokens)
    oversize = sum(1 for c in valid if c["token_count"] > settings.chunk_max_tokens)
    with db() as conn:
        replace_chunks(conn, ctx.document_id, ctx.version_id, valid, tag)
    ctx.info("CHUNK_QUALITY", f"{len(valid)} chunks kept; dropped {empty} empty, {duplicates} duplicate; "
                              f"{short} shorter than {settings.chunk_min_tokens} tokens")
    if oversize:
        ctx.warn("CHUNK_QUALITY", f"{oversize} chunk(s) exceed the {settings.chunk_max_tokens}-token limit")
    if not valid:
        ctx.warn("CHUNK_QUALITY", "no indexable text (pages empty or awaiting review)")
