"""Who may see which chunks.

Ingested case files have no per-user owner in the database, so access is a small configurable policy, read from
SEARCH_ACCESS_RULES_JSON at call time:

    {"default": "allow",
     "roles": {"viewer": {"folders": ["clients/raja"]}},
     "users": {"asha": {"folders": ["clients/kumar"], "case_numbers": ["WP 12/2024"], "document_ids": [7]}}}

- admin is never restricted.
- A user's own rule wins over their role's rule; with neither, `default` applies ("allow", or "deny" for nothing).
- A rule is an allow-list: a chunk is visible when its folder is inside one of the folders, or its case number is listed,
  or its document id is listed. A rule with no entries shows nothing.
- With no rules at all and default "allow" (the setting before anyone configures this), every signed-in user sees every
  live document, the same as the rest of the ingestion API today.
- A policy that cannot be read denies everything (fail closed).

The same decision is made in SQL (`access_sql`, used by every search) and in Python (`AccessScope.allows`, a last check).
"""
import json
import logging
import os
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from app.search.filters import like_escape, normalise_case_number

logger = logging.getLogger("search.access")


@dataclass(frozen=True)
class AccessScope:
    unrestricted: bool = False
    folders: Tuple[str, ...] = ()
    case_numbers: Tuple[str, ...] = ()
    document_ids: Tuple[int, ...] = ()

    @property
    def denies_everything(self) -> bool:
        return not self.unrestricted and not (self.folders or self.case_numbers or self.document_ids)

    def allows(self, document_id: int, metadata: Optional[dict]) -> bool:
        if self.unrestricted:
            return True
        metadata = metadata or {}
        folder = str(metadata.get("folder_path") or "").lower().replace("\\", "/").strip("/")
        in_folder = any(folder == f or folder.startswith(f + "/") for f in self.folders)
        listed_case = bool(set(metadata.get("case_numbers") or []) & set(self.case_numbers))
        return in_folder or listed_case or document_id in self.document_ids


UNRESTRICTED = AccessScope(unrestricted=True)
DENY_ALL = AccessScope()


def _clean_folder(text: str) -> str:
    return str(text).strip().lower().replace("\\", "/").strip("/")


def _scope_from_rule(rule: dict) -> AccessScope:
    return AccessScope(
        folders=tuple(sorted({_clean_folder(f) for f in rule.get("folders", []) if _clean_folder(f)})),
        case_numbers=tuple(sorted({normalise_case_number(str(c)) for c in rule.get("case_numbers", [])})),
        document_ids=tuple(sorted({int(d) for d in rule.get("document_ids", [])})))


def scope_for_user(user: Dict[str, str]) -> AccessScope:
    """The access scope of a signed-in user ({'username', 'role'})."""
    if user.get("role") == "admin":
        return UNRESTRICTED
    raw = os.environ.get("SEARCH_ACCESS_RULES_JSON", "").strip()
    try:
        rules = json.loads(raw) if raw else {}
        rule = rules.get("users", {}).get(user.get("username"))
        if rule is None:  # `is None`, not falsy: an empty rule means "nothing", it must not fall through to the default
            rule = rules.get("roles", {}).get(user.get("role"))
        if rule is not None:
            return _scope_from_rule(rule)
        return DENY_ALL if rules.get("default", "allow") == "deny" else UNRESTRICTED
    except Exception:  # noqa: BLE001 - any problem with the policy must close access, not open it
        logger.error("SEARCH_ACCESS_RULES_JSON cannot be read; access is denied until it is fixed")
        return DENY_ALL


def access_sql(scope: Optional[AccessScope], alias: str = "c") -> Tuple[str, Dict[str, object]]:
    """(' AND (...)' or '', parameters) restricting chunks to what the scope allows. None means no restriction."""
    if scope is None or scope.unrestricted:
        return "", {}
    if scope.denies_everything:
        return " AND FALSE", {}
    parts, params = [], {}
    metadata = f"{alias}.metadata"
    for index, folder in enumerate(scope.folders):
        parts.append(f"(lower({metadata}->>'folder_path') = %(a_folder_{index})s "
                     f"OR lower({metadata}->>'folder_path') LIKE %(a_folder_like_{index})s)")
        params[f"a_folder_{index}"] = folder
        params[f"a_folder_like_{index}"] = like_escape(folder) + "/%"
    for index, case_number in enumerate(scope.case_numbers):
        parts.append(f"{metadata} @> %(a_case_{index})s::jsonb")
        params[f"a_case_{index}"] = json.dumps({"case_numbers": [case_number]})
    if scope.document_ids:
        parts.append(f"{alias}.document_id = ANY(%(a_documents)s)")
        params["a_documents"] = list(scope.document_ids)
    return f" AND ({' OR '.join(parts)})", params
