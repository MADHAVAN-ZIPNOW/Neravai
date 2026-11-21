"""Metadata filters, turned into SQL conditions on document_chunks (alias `c`).

The same fragment is used by every search method, so filters are part of the query itself: nothing is filtered after
retrieval. Containment tests (`metadata @> ...`) use the GIN index on `metadata`.
"""
import json
import re
from dataclasses import dataclass
from datetime import date as Date
from typing import Any, Dict, Optional, Tuple

CASE_NUMBER_RE = re.compile(
    r"^\s*([A-Za-z][A-Za-z.\s()]*?)\s*[.\s]\s*(?:Nos?\.?\s*)?(\d{1,6})\s*(?:of|/|-)\s*(\d{4}|\d{2})\s*$", re.I)


@dataclass(frozen=True)
class SearchFilters:
    court: Optional[str] = None
    case_number: Optional[str] = None
    document_type: Optional[str] = None
    language: Optional[str] = None
    folder: Optional[str] = None
    date: Optional[Date] = None  # exactly this document date
    date_from: Optional[Date] = None
    date_to: Optional[Date] = None
    document_ids: Tuple[int, ...] = ()
    version: Optional[int] = None
    access: Optional[Any] = None  # an app.search.access.AccessScope: what the signed-in user may see; set by the API layer


def normalise_case_number(text: str) -> str:
    """'W.P. No. 1234 of 24' or 'wp 1234/2024' -> 'WP 1234/2024', the form ingestion stores. Other shapes pass through."""
    match = CASE_NUMBER_RE.match(text)
    if not match:
        return text.strip()
    prefix, number, year = match.groups()
    letters = re.sub(r"[^A-Za-z]", "", prefix).upper()
    if not letters:
        return text.strip()
    year = year if len(year) == 4 else ("19" if int(year) >= 50 else "20") + year
    return f"{letters} {number}/{year}"


def like_escape(text: str) -> str:
    """Text safe to put inside a LIKE pattern (the characters % and _ lose their wildcard meaning)."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def like_contains(text: str) -> str:
    return f"%{like_escape(text)}%"


def build_filter_sql(filters: Optional[SearchFilters], alias: str = "c") -> Tuple[str, Dict[str, object]]:
    """(' AND ... ' or '', named parameters). Parameter names start with f_ (access rules: a_) so they never clash."""
    if filters is None:
        return "", {}
    from app.search.access import access_sql  # late import: access.py uses helpers from this module

    access_part, access_params = access_sql(filters.access, alias)
    conditions, params, contains = [], {}, {}
    metadata = f"{alias}.metadata"
    if filters.court:
        conditions.append(f"{metadata}->>'court' ILIKE %(f_court)s")
        params["f_court"] = like_contains(filters.court.strip())
    if filters.case_number:
        contains["case_numbers"] = [normalise_case_number(filters.case_number)]
    if filters.document_type:
        contains["document_type"] = filters.document_type.strip().lower()
    if filters.language:
        contains["language"] = filters.language.strip().lower()
    if filters.version is not None:
        contains["version_number"] = filters.version
    if contains:
        conditions.append(f"{metadata} @> %(f_contains)s::jsonb")
        params["f_contains"] = json.dumps(contains)
    if filters.folder:
        conditions.append(f"{metadata}->>'folder_path' ILIKE %(f_folder)s")
        params["f_folder"] = like_contains(filters.folder.strip().replace("\\", "/"))
    low, high = filters.date or filters.date_from, filters.date or filters.date_to
    if low:  # document_date is stored as an ISO string, which sorts the same way dates do
        conditions.append(f"{metadata}->>'document_date' >= %(f_date_from)s")
        params["f_date_from"] = low.isoformat()
    if high:
        conditions.append(f"{metadata}->>'document_date' <= %(f_date_to)s")
        params["f_date_to"] = high.isoformat()
    if filters.document_ids:
        conditions.append(f"{alias}.document_id = ANY(%(f_document_ids)s)")
        params["f_document_ids"] = list(filters.document_ids)
    return "".join(f" AND {condition}" for condition in conditions) + access_part, {**params, **access_params}
