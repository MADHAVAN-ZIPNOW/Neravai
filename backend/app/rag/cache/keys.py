"""Cache keys (A6). A key is an HMAC-SHA256 of EVERY input that can change a result, so two requests share an entry only when a fresh
computation would see exactly the same inputs:

  question (whitespace/Unicode-normalised, never case-folded), detected language, conversation history, caller filters, the user (name and
  role), the AccessScope, the live-version state (a fingerprint of every live chunk of every ACTIVE version), the live embedding tag, the
  access-rules policy, the API contract version, the prompt versions AND content hashes, and the whole RagSettings except the A6 operations
  block: retrieval, query-intelligence, quality and reranker configuration, model name and options, token budget, refusal policy.
  The query cache adds the retrieval plan (queries, methods, top_k, hard and metadata filters).

The key material is never stored: only the HMAC (hex) is used as the key, with a secret drawn at random when the process starts. A second
HMAC of the same material is the key that seals (encrypts) the entry, so an entry can only be opened by a request that carries the same
question, user, scope and filters. Nothing here is logged.
"""
import hashlib
import hmac
import json
import os
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional

from app.rag.models import RagRequest, UserScope
from app.rag.prompting.registry import PromptError, load_prompt
from app.rag.settings import RagSettings

CACHE_FORMAT = "a6.1"  # bump to orphan every entry when the cached shape changes
API_CONTRACT_VERSION = "rag-answers.v1"  # the RagAnswer response contract; a cached answer is served only under the same one


@dataclass(frozen=True)
class CacheKey:
    key: str  # hex HMAC: safe to use as a dictionary key and to show in a debug view
    seal_key: bytes = b""

    def __repr__(self) -> str:  # never print the sealing key
        return f"CacheKey({self.key[:12]}...)"


def normalize_question(question: str) -> str:
    """Unicode NFC and single spaces. Case is kept: 'W.P.' and 'w.p.' may matter to the searches."""
    return " ".join(unicodedata.normalize("NFC", question).split())


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def access_policy_fingerprint() -> str:
    """The access-rules policy every AccessScope is derived from: a change here is a security-policy change."""
    return hashlib.sha256(os.environ.get("SEARCH_ACCESS_RULES_JSON", "").strip().encode("utf-8")).hexdigest()


def prompt_hashes(settings: RagSettings) -> Dict[str, str]:
    hashes = {}
    for name, version in (("answer", settings.prompt_version), ("query_intelligence", settings.query.prompt_version)):
        try:
            hashes[name] = f"{version}:{load_prompt(name, version).content_hash}"
        except (PromptError, OSError):
            hashes[name] = f"{version}:unavailable"
    return hashes


def default_embedding_tag() -> str:
    from app.db.chunks_repo import live_tag  # late import: needs the application settings
    return live_tag()


def scope_part(scope: UserScope) -> Dict[str, Any]:
    access = scope.access
    return {"user": scope.username, "role": scope.role, "unrestricted": bool(access.unrestricted), "folders": sorted(access.folders),
            "case_numbers": sorted(access.case_numbers), "document_ids": sorted(access.document_ids),
            "private_owner": access.private_owner}


class KeyBuilder:
    def __init__(self, settings: RagSettings, secret: Optional[bytes] = None, prompts: Optional[Mapping[str, str]] = None,
                 embedding_tag: Callable[[], str] = default_embedding_tag, policy: Callable[[], str] = access_policy_fingerprint) -> None:
        self.settings = settings
        self._secret = secret or os.urandom(32)
        self.prompts = dict(prompts) if prompts is not None else prompt_hashes(settings)
        self.embedding_tag, self.policy = embedding_tag, policy

    def configuration(self) -> Dict[str, Any]:
        """Every setting that can change a result: all of RagSettings except the operations block (cache, tracing, metrics)."""
        return {"settings": self.settings.model_dump(mode="json", exclude={"ops"}), "prompts": dict(sorted(self.prompts.items())),
                "embedding_tag": self.embedding_tag(), "access_policy": self.policy(), "contract": API_CONTRACT_VERSION, "format": CACHE_FORMAT}

    def material(self, namespace: str, request: RagRequest, scope: UserScope, language: str, live_state: str,
                 extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        return {
            "namespace": namespace,
            "question": normalize_question(request.question),
            "language": language,
            "history": [[turn.role, turn.content] for turn in request.history],
            "filters": request.filters.model_dump(mode="json"),
            "as_of": request.options.as_of.isoformat() if request.options.as_of else None,
            "scope": scope_part(scope),
            "live_state": live_state,
            "configuration": self.configuration(),
            "extra": dict(extra or {}),
        }

    def derive(self, material: Mapping[str, Any]) -> CacheKey:
        raw = canonical(material)
        return CacheKey(key=hmac.new(self._secret, b"key\x00" + raw, hashlib.sha256).hexdigest(),
                        seal_key=hmac.new(self._secret, b"seal\x00" + raw, hashlib.sha256).digest())

    def key_for(self, namespace: str, request: RagRequest, scope: UserScope, language: str, live_state: str,
                extra: Optional[Mapping[str, Any]] = None) -> CacheKey:
        return self.derive(self.material(namespace, request, scope, language, live_state, extra))
