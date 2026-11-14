"""The builder pipeline: extracted text in, draft template JSON plus a review report out. Pure orchestration; it
touches no database and no file, so every step can be tested with plain text. Stage names are shown in the dashboard."""
import time
from dataclasses import dataclass
from typing import Callable, Optional

from pydantic import ValidationError

from app.petition.builder import verify
from app.petition.builder.assemble import assemble
from app.petition.builder.document import Meta, build_document
from app.petition.builder.facts import collect, propagate
from app.petition.builder.identify import Identity, identify
from app.petition.builder.match import Candidate, Suggestion, suggest
from app.petition.builder.model import ExtractedDocument, Flag
from app.petition.builder.naming import resolve
from app.petition.builder.registry import Registry
from app.petition.builder.segment import split_sections
from app.petition.schemas.template_schema import TemplateDocument
from app.petition.services.template_validation import run_checks

STAGES = ("segment", "find_facts", "build_template", "verify", "compare")
Progress = Callable[[str, str, str, int], None]  # stage, status, detail, duration_ms


@dataclass
class BuildOutcome:
    document: dict
    report: dict
    identity: Identity


def _timed(progress: Progress, stage: str):
    start = time.monotonic()
    progress(stage, "started", "", 0)
    return lambda status="done", detail="": progress(stage, status, detail, int((time.monotonic() - start) * 1000))


def _text_of(segments, kinds: tuple[str, ...]) -> str:
    return " ".join(p.text for s in segments if s.kind in kinds for p in s.paras)


def _score(checks: list[verify.Check], flags: list[Flag]) -> float:
    penalty = sum(0.4 if c.status == "fail" else 0.1 for c in checks if c.status != "pass")
    penalty += min(0.3, 0.03 * sum(1 for f in flags if f.severity == "warning"))
    return round(max(0.0, 1.0 - penalty), 2)


def _schema_checks(document: dict) -> list[verify.Check]:
    """The same rules the upload endpoint applies; a template failing them could not be saved."""
    try:
        parsed = TemplateDocument.model_validate(document)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors(
            include_url=False, include_context=False, include_input=False))[:400]
        return [verify.Check("the template matches the template schema", "fail", problems)]
    failed = [c for c in run_checks(parsed) if c.status == "fail"]
    return [verify.Check(c.check_name, "fail", c.details or "") for c in failed] or [
        verify.Check("the template passes the upload rules", "pass")]


def _preview(value: str) -> str:
    return f"{value[:1]}… ({len(value)} chars)"


def _fact_rows(registry: Registry) -> list[dict]:
    return [{"fact_type": f.kind, "variable": f.variable or None, "page": f.page, "section": f.section_id,
             "confidence": round(f.confidence, 2), "needs_confirmation": f.needs_confirmation, "removed_only": f.dropped,
             "preview": _preview(f.value)} for f in registry.facts]


def build_template(extracted: ExtractedDocument, source_id: str, ask: Optional[Callable[[str], Optional[str]]],
                   candidates: Callable[[str, str], list[Candidate]], existing_names: set[str],
                   progress: Progress, model_summary: Optional[dict] = None) -> BuildOutcome:
    done = _timed(progress, "segment")
    segments = split_sections(extracted.paras)
    if not segments:
        done("failed", "No sections could be found in the text.")
        raise ValueError("No sections could be found in the text.")
    done("done", f"{len(segments)} sections")

    done = _timed(progress, "find_facts")
    registry = Registry()
    hits = collect(segments, registry)
    flags = propagate(segments, hits, registry)
    done("done", f"{len(registry.facts)} facts found")

    done = _timed(progress, "build_template")
    sections, more_flags, separate = assemble(segments, hits, registry, ask)
    flags += more_flags
    swept = verify.sweep(sections, registry)
    done("done", f"{len(sections)} sections, {swept} leftover fact(s) swept")

    done = _timed(progress, "verify")
    title = _text_of(segments, ("title",))
    heading = _text_of(segments, ("court_heading",))
    identity = identify(title, heading, " ".join(p.text for p in extracted.paras), _text_of(segments, ("prayer",)))
    checks = verify.run_all(sections, registry, extracted.warnings, [p.text for p in extracted.paras])
    pairs = [(s.section_id, s.text) for s in sections]
    found = candidates(identity.petition_type, identity.language.capitalize())
    suggestion: Suggestion = suggest(pairs, found)
    name, version = resolve(suggestion.decision if suggestion.decision != "duplicate" else "new_template", identity,
                            suggestion.base_template_name, suggestion.base_version, None, existing_names)
    questions = list(identity.notes) + [f.message for f in flags if f.severity == "warning"]
    meta = Meta(name, identity.petition_type, identity.jurisdiction, identity.language.capitalize(), version, source_id,
                questions[:20])
    document = build_document(meta, sections, registry, flags, separate, True)
    checks += _schema_checks(document)
    ok = all(c.status != "fail" for c in checks)
    document["validation_summary"]["is_valid"] = ok
    document["quality_checks"]["all_placeholders_valid"] = ok
    if suggestion.decision == "duplicate":
        flags.append(Flag("blocker", "duplicate_template", suggestion.reason))
    done("done" if ok else "failed", "; ".join(f"{c.name}: {c.details}" for c in checks if c.status == "fail")[:300])

    done = _timed(progress, "compare")
    done("done", suggestion.decision)
    blocked = (not ok) or any(f.severity == "blocker" for f in flags)
    report = {
        "identity": {"petition_type": identity.petition_type, "petition_type_confidence": identity.petition_type_confidence,
                     "jurisdiction": identity.jurisdiction, "language": identity.language, "notes": identity.notes},
        "extraction": {"method": extracted.method, "pages": extracted.page_count, "paragraphs": len(extracted.paras),
                       "warnings": extracted.warnings},
        "stats": {"sections": len(sections), "variables": len(document["template_fields"]),
                  "facts_removed": len(registry.facts), "model": model_summary or {}},
        "removed_facts": _fact_rows(registry),
        "flags": [{"severity": f.severity, "code": f.code, "message": f.message, "section": f.section_id} for f in flags],
        "checks": [{"name": c.name, "status": c.status, "details": c.details} for c in checks],
        "confidence": _score(checks, flags),
        "recommendation": "blocked" if blocked else "ready_for_review",
        "match": {"decision": suggestion.decision, "similarity": suggestion.similarity, "reason": suggestion.reason,
                  "base_template_id": suggestion.base_template_id, "base_template_name": suggestion.base_template_name,
                  "base_version": suggestion.base_version, "changes": suggestion.changes},
        "separate_filings": [s["document_type"] for s in separate]}
    return BuildOutcome(document, report, identity)
