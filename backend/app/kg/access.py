"""Access metadata for graph nodes and relationships, built on the existing AccessScope (app/search/access.py).

Every node and relationship that can lead back to a chunk carries: document_id, folder_path, case_numbers, a derived access_scope label,
kg_env, and the nullable workspace_id / tenant_id (reserved for the future; NEVER used for an access decision).

Rules:
- Every decision goes through AccessScope.allows (in Python) or the predicate from `access_cypher` (in Cypher, the same rules as `access_sql`).
- Fail closed: missing, malformed or unreadable metadata is an error at write time and "not allowed" at read time; an absent scope is denied
  (in the search SQL, None means "no restriction"; in the graph it never does).
- `access_scope` is a human/audit label. It is not read back to decide anything.
"""
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from app.search.access import AccessScope
from app.search.filters import normalise_case_number


class KgAccessError(ValueError):
    """The access metadata is missing or invalid. `code` is an ERROR_CODE (never text from a document)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _folder(text: str) -> str:
    return str(text).strip().lower().replace("\\", "/").strip("/")


def _optional_id(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise KgAccessError("ACCESS_OWNER_ID_INVALID")
    return value.strip()


def derive_scope_label(document_id: int, folder: str, cases: Tuple[str, ...]) -> str:
    """A readable label for audits: the narrowest thing the access rules can name for this item."""
    if folder:
        return f"folder:{folder}"
    if cases:
        return f"case:{cases[0]}"
    return f"document:{document_id}"


@dataclass(frozen=True)
class KgAccess:
    document_id: int
    folder_path: str
    case_numbers: Tuple[str, ...]
    access_scope: str
    workspace_id: Optional[str] = None   # future use only; not an access input
    tenant_id: Optional[str] = None      # future use only; not an access input

    @classmethod
    def build(cls, document_id: Any, folder_path: Any, case_numbers: Any, workspace_id: Any = None, tenant_id: Any = None) -> "KgAccess":
        if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id < 1:
            raise KgAccessError("ACCESS_DOCUMENT_ID_INVALID")
        if folder_path is not None and not isinstance(folder_path, str):
            raise KgAccessError("ACCESS_FOLDER_INVALID")
        if case_numbers is None:
            case_numbers = []
        if not isinstance(case_numbers, (list, tuple)) or any(not isinstance(c, str) for c in case_numbers):
            raise KgAccessError("ACCESS_CASE_NUMBERS_INVALID")
        folder = _folder(folder_path or "")
        cases = tuple(sorted({normalise_case_number(c) for c in case_numbers if c.strip()}))
        if not folder and not cases:
            raise KgAccessError("ACCESS_METADATA_MISSING")   # nothing to decide access on: refuse rather than guess
        return cls(document_id, folder, cases, derive_scope_label(document_id, folder, cases), _optional_id(workspace_id), _optional_id(tenant_id))

    @classmethod
    def from_chunk(cls, document_id: Any, metadata: Any) -> "KgAccess":
        """From a document id and the chunk's metadata (the same JSON the search access filter reads: folder_path, case_numbers)."""
        if not isinstance(metadata, Mapping) or not metadata:
            raise KgAccessError("ACCESS_METADATA_MISSING")
        return cls.build(document_id, metadata.get("folder_path"), metadata.get("case_numbers"))

    @classmethod
    def from_properties(cls, properties: Any) -> "KgAccess":
        """From a node or relationship read back out of the graph. Anything unreadable raises KgAccessError."""
        if not isinstance(properties, Mapping):
            raise KgAccessError("ACCESS_METADATA_MISSING")
        return cls.build(properties.get("document_id"), properties.get("folder_path"), properties.get("case_numbers"),
                         properties.get("workspace_id"), properties.get("tenant_id"))

    def metadata(self) -> Dict[str, Any]:
        """The shape AccessScope.allows expects."""
        return {"folder_path": self.folder_path, "case_numbers": list(self.case_numbers)}

    def allows(self, scope: Optional[AccessScope]) -> bool:
        """Deny without a scope. Otherwise exactly the existing AccessScope decision; workspace_id and tenant_id play no part."""
        if scope is None:
            return False
        return scope.allows(self.document_id, self.metadata())

    def to_properties(self, kg_env: str) -> Dict[str, Any]:
        """The properties written on every node and relationship. None values are left out (Neo4j does not store null)."""
        props = {"document_id": self.document_id, "folder_path": self.folder_path, "case_numbers": list(self.case_numbers),
                 "access_scope": self.access_scope, "kg_env": kg_env, "workspace_id": self.workspace_id, "tenant_id": self.tenant_id}
        return {key: value for key, value in props.items() if value is not None}


def filter_allowed(rows: Iterable[Mapping[str, Any]], scope: Optional[AccessScope]) -> Tuple[List[Mapping[str, Any]], int]:
    """Keep only rows whose access properties the scope allows. A row with missing or invalid metadata is dropped, never passed through.
    Returns (allowed rows, number dropped)."""
    kept, dropped = [], 0
    for row in rows:
        try:
            ok = KgAccess.from_properties(row).allows(scope)
        except KgAccessError:
            ok = False
        if ok:
            kept.append(row)
        else:
            dropped += 1
    return kept, dropped


def access_cypher(scope: Optional[AccessScope], alias: str = "n") -> Tuple[str, Dict[str, Any]]:
    """(' AND (...)', parameters): the same rules as app.search.access.access_sql, for a node or relationship alias in a Cypher WHERE clause.

    Used BEFORE traversal so the graph never walks into, or returns metadata about, a document the user cannot see. Values travel only
    as parameters. An absent scope or one that denies everything gives ' AND false'; only an unrestricted scope adds nothing."""
    if not alias.isidentifier():
        raise ValueError("alias must be a plain identifier")
    if scope is None or (not scope.unrestricted and scope.denies_everything):
        return " AND false", {}
    if scope.unrestricted:
        return "", {}
    parts: List[str] = []
    params: Dict[str, Any] = {}
    for index, folder in enumerate(scope.folders):
        parts.append(f"({alias}.folder_path = $a_folder_{index} OR {alias}.folder_path STARTS WITH $a_folder_prefix_{index})")
        params[f"a_folder_{index}"] = folder
        params[f"a_folder_prefix_{index}"] = folder + "/"
    if scope.case_numbers:
        parts.append(f"any(c IN coalesce({alias}.case_numbers, []) WHERE c IN $a_cases)")
        params["a_cases"] = list(scope.case_numbers)
    if scope.document_ids:
        parts.append(f"{alias}.document_id IN $a_documents")
        params["a_documents"] = list(scope.document_ids)
    return f" AND ({' OR '.join(parts)})", params
