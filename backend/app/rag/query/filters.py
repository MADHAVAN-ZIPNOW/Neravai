"""Safe metadata filters from the question's entities, for the metadata-filtered searches ONLY.

Rules (each one has a test):
- only `certain` entities become filters; a date ("the notice dated 12.03.2023") never does, a year only when written as a period;
- one value per field: two case numbers or two courts in one question is uncertain, so neither is applied;
- a field the caller already filtered is never touched (the caller wins), and the result always carries the caller's AccessScope;
- an extracted filter can only narrow a search: it is ANDed with the caller's filters and the AccessScope, and live-version filtering is
  part of every search's SQL, so no extracted value can reach a chunk the plain search could not.
"""
import dataclasses
from datetime import date
from typing import Dict, List, Optional, Tuple

from app.rag.query.models import Entity, QueryAnalysis
from app.search.filters import SearchFilters

FIELDS = {"case_number": "case_number", "court": "court", "document_type": "document_type", "language": "language"}


def extract_filters(analysis: QueryAnalysis, hard: SearchFilters) -> Tuple[Optional[SearchFilters], Tuple[str, ...], Tuple[str, ...]]:
    """(filters for the metadata searches or None, names applied, names skipped)."""
    by_kind: Dict[str, List[Entity]] = {}
    for entity in analysis.entities:
        by_kind.setdefault(entity.kind, []).append(entity)
    values: Dict[str, object] = {}
    applied: List[str] = []
    skipped: List[str] = []
    for kind, field in FIELDS.items():
        candidates = by_kind.get(kind, [])
        if not candidates:
            continue
        values_found = {e.value for e in candidates}
        if len(values_found) != 1 or not all(e.certain for e in candidates):
            skipped.append(field)
        elif getattr(hard, field) not in (None, ()):
            skipped.append(field)  # the caller's own filter on this field wins
        else:
            values[field] = values_found.pop()
            applied.append(field)
    year = _year_range(by_kind.get("year", []), analysis)
    if year == "skip":
        skipped.append("date_range")
    elif year:
        if hard.date or hard.date_from or hard.date_to:
            skipped.append("date_range")
        else:
            values["date_from"], values["date_to"] = year
            applied.append("date_range")
    if not values:
        return None, (), tuple(skipped)
    return dataclasses.replace(hard, **values), tuple(applied), tuple(skipped)


def _year_range(years: List[Entity], analysis: QueryAnalysis):
    """A whole-year document-date range, only for a request to list documents ("Tamil petitions from 2023"). Elsewhere a year is an
    event year, not a document date, so it is not applied."""
    if not years:
        return None
    if len(years) != 1 or not years[0].certain or analysis.question_type != "document_lookup":
        return "skip"
    year = int(years[0].value)
    return date(year, 1, 1), date(year, 12, 31)
