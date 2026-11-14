from app.db.connection import db
from app.db.documents_repo import load_blocks, replace_blocks
from app.pipeline.context import JobContext
from app.pipeline.structure_rules import heading_kind, is_title_like, paragraph_number

CONTENT_TYPES = ("paragraph", "heading", "table")


def block_dict(row: dict) -> dict:
    return {key: row[key] for key in (
        "page_number", "block_type", "layout_type", "section_title", "section_kind",
        "paragraph_number", "group_index", "text",
    )}


def structure(ctx: JobContext) -> None:
    with db() as conn:
        blocks = [block_dict(r) for r in load_blocks(conn, ctx.version_id)]
    title, kind, headings, annexures = "Document", "GENERAL", 0, 0
    first_content = True
    for block in blocks:
        if block["block_type"] in CONTENT_TYPES and block["block_type"] != "table":
            found = heading_kind(block["text"])
            if found:
                title, kind = block["text"].strip()[:200], found
                block["block_type"] = "heading"
                headings += 1
                annexures += found == "ANNEXURE"
            elif first_content and is_title_like(block["text"]):
                title, kind = "Title page", "TITLE_PAGE"
            if block["block_type"] == "paragraph":
                block["paragraph_number"] = paragraph_number(block["text"])
            first_content = False
        block["section_title"], block["section_kind"] = title, kind
    with db() as conn:
        replace_blocks(conn, ctx.version_id, blocks)
    ctx.meta["structure"] = {"headings": headings, "annexures": annexures}
    ctx.save_meta()
    ctx.info("STRUCTURING", f"{headings} headings detected, {annexures} annexure section(s)")


def group_paragraphs(ctx: JobContext) -> None:
    with db() as conn:
        blocks = [block_dict(r) for r in load_blocks(conn, ctx.version_id)]
    group, previous_section, leader_number = -1, None, None
    for block in blocks:
        section = (block["section_kind"], block["section_title"])
        starts_group = (
            section != previous_section
            or block["block_type"] in ("heading", "table", "table_review")
            or block["paragraph_number"] is not None
        )
        if starts_group:
            group += 1
            leader_number = block["paragraph_number"]
        elif block["block_type"] in CONTENT_TYPES:
            block["paragraph_number"] = leader_number
        block["group_index"] = group
        previous_section = section
    with db() as conn:
        replace_blocks(conn, ctx.version_id, blocks)
    ctx.info("PARAGRAPH_GROUPING", f"{group + 1} paragraph groups")
