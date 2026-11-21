"""Stage 4: a last check that nothing leaves that is staged, not live, not active, or not allowed for this user.

The database layer already loads only visible chunks, so in normal operation this removes nothing. It is the guard that
still holds if a chunk reaches fusion some other way.
"""
from typing import List, Optional, Tuple

from app.search.access import AccessScope
from app.search.result_fusion.models import FusionGroup

STAGING_MARK = "~staging"


def is_visible(group: FusionGroup, live_tag: str, scope: Optional[AccessScope]) -> bool:
    chunk = group.chunk
    if chunk.embedding_model_version != live_tag or STAGING_MARK in chunk.embedding_model_version:
        return False
    if chunk.version_status != "ACTIVE":
        return False
    return scope is None or scope.allows(chunk.document_id, chunk.metadata)


def enforce_visibility(groups: List[FusionGroup], live_tag: str, scope: Optional[AccessScope]) -> Tuple[List[FusionGroup], int]:
    """(chunks that may be returned, how many were removed)."""
    allowed = [g for g in groups if is_visible(g, live_tag, scope)]
    return allowed, len(groups) - len(allowed)
