import json
from typing import List, Tuple

from app.core.config import settings
from app.db.chunks_repo import activate_version, live_tag, promote_staging, save_test_results
from app.db.connection import db
from app.db.documents_repo import get_version, load_blocks, load_pages
from app.pipeline.chunk_stage import chunk_tag
from app.pipeline.context import JobContext
from app.pipeline.errors import PermanentError
from app.pipeline.rollback import rollback_new_version
from app.pipeline.structure_rules import heading_kind
from app.pipeline.text_quality import assess
from app.services import cache_hooks

Result = Tuple[str, bool, dict, bool]  # name, passed, details, mandatory


class ActivationFailed(Exception):
    pass


def source_page_count(ctx: JobContext) -> int:
    if ctx.meta["normalized_kind"] == "pages":
        with open(ctx.meta["pages_json"], encoding="utf-8") as handle:
            return len(json.load(handle))
    import fitz

    with fitz.open(ctx.normalized_pdf) as document:
        return document.page_count


def rollback_works(conn, document_id: int, version_id: int) -> bool:
    """Prove a failed write leaves nothing behind: insert a probe row inside a savepoint and roll back."""
    count_sql = "SELECT count(*) AS n FROM document_chunks WHERE document_version_id = %s"
    before = conn.execute(count_sql, (version_id,)).fetchone()["n"]
    with conn.transaction(force_rollback=True):
        conn.execute(
            "INSERT INTO document_chunks (document_id, document_version_id, chunk_index, start_page, end_page, "
            "content, token_count, content_hash, embedding_model, embedding_model_version) "
            "VALUES (%s, %s, -1, 1, 1, 'rollback-probe', 1, repeat('0', 64), 'probe', 'rollback-probe')",
            (document_id, version_id))
        inside = conn.execute(count_sql, (version_id,)).fetchone()["n"]
    after = conn.execute(count_sql, (version_id,)).fetchone()["n"]
    return inside == before + 1 and after == before


def run_checks(conn, ctx: JobContext, tag: str) -> List[Result]:
    version = get_version(conn, ctx.version_id)
    pages = load_pages(conn, ctx.version_id)
    blocks = load_blocks(conn, ctx.version_id)
    chunks = conn.execute(
        "SELECT chunk_index, start_page, end_page, content, content_hash, token_count, "
        "(embedding IS NOT NULL) AS has_embedding FROM document_chunks "
        "WHERE document_version_id = %s AND embedding_model_version = %s ORDER BY chunk_index",
        (ctx.version_id, tag)).fetchall()
    expected_pages = source_page_count(ctx)
    page_numbers = [p["page_number"] for p in pages]
    contents = [c["content"] for c in chunks]
    tables = [b["text"].split("\n")[0] for b in blocks if b["block_type"] == "table"]
    page_total = version["page_count"] or 0
    unreadable = sum(1 for text in contents if assess(text).verdict == "garbled")
    return [
        ("page_count", len(pages) == expected_pages == page_total, {"expected": expected_pages, "stored": len(pages)}, True),
        ("readable_text", unreadable == 0, {"unreadable_chunks": unreadable}, True),
        ("no_missing_pages", page_numbers == list(range(1, expected_pages + 1)), {}, True),
        ("page_text_mapping", all(p["text"] is not None for p in pages), {}, True),
        ("no_duplicate_chunks", len({c["content_hash"] for c in chunks}) == len(chunks), {}, True),
        ("embedding_count", all(c["has_embedding"] for c in chunks), {"chunks": len(chunks)}, True),
        ("chunk_page_metadata", all(1 <= c["start_page"] <= c["end_page"] <= page_total for c in chunks), {}, True),
        ("no_partial_indexing", [c["chunk_index"] for c in chunks] == list(range(len(chunks))), {}, True),
        ("section_detection", page_total < 3 or ctx.meta.get("structure", {}).get("headings", 0) > 0,
         {"headings": ctx.meta.get("structure", {}).get("headings", 0)}, False),
        ("annexure_separation", not any(heading_kind(line) == "ANNEXURE" for text in contents
                                        for line in text.split("\n")[1:]), {}, False),
        ("table_extraction", all(any(t in text for text in contents) for t in tables), {"tables": len(tables)}, False),
    ]


def activate(ctx: JobContext, tag: str) -> List[Result]:
    extra: List[Result] = []
    with db() as conn:
        if tag != live_tag():
            promote_staging(conn, ctx.version_id, tag)
        activate_version(conn, ctx.document_id, ctx.version_id)
        leaked = conn.execute(
            "SELECT count(*) AS n FROM document_chunks WHERE document_id = %s AND document_version_id <> %s",
            (ctx.document_id, ctx.version_id)).fetchone()["n"]
        extra.append(("no_old_version_leakage", leaked == 0, {"leaked": leaked}, True))
        extra.append(("rollback_works", rollback_works(conn, ctx.document_id, ctx.version_id), {}, True))
        if not all(passed for _n, passed, _d, _m in extra):
            raise ActivationFailed(extra)  # leaving the block rolls the whole swap back
    return extra


def fail_acceptance(ctx: JobContext, tag: str, results: List[Result], names: list) -> None:
    with db() as conn:
        save_test_results(conn, ctx.job_id, ctx.version_id, [(n, p, d) for n, p, d, _m in results])
    rollback_new_version(ctx.job_id, ctx.version_id, tag)
    raise PermanentError(f"acceptance tests failed: {', '.join(names)}; new version rolled back", "failed")


def acceptance(ctx: JobContext) -> None:
    tag = chunk_tag(ctx)
    with db() as conn:
        results = run_checks(conn, ctx, tag)
    failed = [n for n, passed, _d, mandatory in results if mandatory and not passed]
    if failed:
        fail_acceptance(ctx, tag, results, failed)
    try:
        results += activate(ctx, tag)
    except ActivationFailed as error:
        results += error.args[0]
        fail_acceptance(ctx, tag, results, [n for n, p, _d, _m in error.args[0] if not p])
    cache_hooks.version_activated(ctx.document_id, ctx.version_id)  # the swap is committed: cached answers from the previous version go (never raises)
    with db() as conn:
        save_test_results(conn, ctx.job_id, ctx.version_id, [(n, p, d) for n, p, d, _m in results])
    for name, passed, _details, mandatory in results:
        if not passed and not mandatory:
            ctx.warn("ACCEPTANCE_TESTING", f"check '{name}' did not pass")
    ctx.info("ACCEPTANCE_TESTING", f"{len(results)} checks run; version is now active "
                                   f"(embedding model {settings.embedding_model_version})")
