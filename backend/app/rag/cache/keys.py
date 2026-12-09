"""Cache keys (A6). A key is an HMAC-SHA256 of EVERY input that can change a result, so two requests share an entry only when a fresh
computation would see exactly the same inputs:

  question (whitespace/Unicode-normalised, never case-folded), detected language, conversation history, caller filters, the user (name and
  role), the AccessScope, the live-version state (a fingerprint of every live chunk of every ACTIVE version), the live embedding tag, the
  access-rules policy, the API contract version, the prompt versions AND content hashes, and the whole RagSettings except the A6 operations
  block: retrieval, query-intelligence, quality and reranker configuration, model name and options, token budget, refusal policy.
  The query cache adds the retrieval plan (queries, methods, top_k, hard and metadata filters).

The key material is never stored: only the HMAC (hex) is used as the key, with a secret. The secret is RAG_CACHE_KEY_SECRET when it is set and valid (so every
process and every restart derives the same keys, which a shared cache needs); otherwise it is drawn at random when the process starts, which is
right for the in-process MemoryCacheStore. A shared (Redis) cache must never start on a random secret: see choose_cache_backend. A second
HMAC of the same material is the key that seals (encrypts) the entry, so an entry can only be opened by a request that carries the same
question, user, scope and filters. Nothing here is logged, and the secret value is never part of an error message.
"""
import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from app.rag.models import RagRequest, UserScope
from app.rag.prompting.registry import PromptError, load_prompt
from app.rag.settings import RagSettings

CACHE_FORMAT = "a6.2"  # bump to orphan every entry when the cached shape changes (a6.2: the cached answer is in its FINAL wording, see RagService.answer)
API_CONTRACT_VERSION = "rag-answers.v1"  # the RagAnswer response contract; a cached answer is served only under the same one

logger = logging.getLogger("rag.cache")
SECRET_ENV = "RAG_CACHE_KEY_SECRET"
MIN_SECRET_BYTES = 32  # 256 bits
MIN_DISTINCT_BYTES = 8  # rejects placeholders such as "aaaa..." or "0000..." that are long but carry no key material
HOW_TO_MAKE = 'python -c "import secrets; print(secrets.token_hex(32))"'


class CacheSecretError(ValueError):
    """RAG_CACHE_KEY_SECRET is missing or unusable. `code` is one of secret_missing | secret_invalid; the message never holds the value."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{SECRET_ENV}: {detail}")
        self.code = code


def decode_secret(raw: str) -> bytes:
    """The key material in `raw`: hexadecimal, or base64 (standard or URL-safe), that decodes to at least 32 bytes with real variety.
    A pass phrase is refused on purpose: it is not secure key material. Raises CacheSecretError (code secret_invalid)."""
    text = raw.strip()
    material: Optional[bytes] = None
    try:
        material = bytes.fromhex(text) if len(text) % 2 == 0 else None
    except ValueError:
        material = None
    if material is None:
        try:
            padded = text.replace("-", "+").replace("_", "/")
            material = base64.b64decode(padded + "=" * (-len(padded) % 4), validate=True)
        except (binascii.Error, ValueError):
            raise CacheSecretError("secret_invalid", f"must be hexadecimal or base64 of at least {MIN_SECRET_BYTES} random bytes (make one with: {HOW_TO_MAKE})") from None
    if len(material) < MIN_SECRET_BYTES:
        raise CacheSecretError("secret_invalid", f"holds {len(material)} bytes; at least {MIN_SECRET_BYTES} are required (make one with: {HOW_TO_MAKE})")
    if len(set(material)) < MIN_DISTINCT_BYTES:
        raise CacheSecretError("secret_invalid", f"is not random key material (make one with: {HOW_TO_MAKE})")
    return material


def secret_from_env(environ: Optional[Mapping[str, str]] = None) -> Optional[bytes]:
    """The configured secret, None when RAG_CACHE_KEY_SECRET is unset or blank. Raises CacheSecretError when it is set but unusable."""
    environ = os.environ if environ is None else environ
    raw = environ.get(SECRET_ENV)
    if raw is None or not raw.strip():
        return None
    return decode_secret(raw)


def choose_cache_backend(requested: str, environ: Optional[Mapping[str, str]] = None) -> Tuple[str, Optional[str]]:
    """(backend to use, reason code when it is not the one requested). A shared Redis cache needs the same keys in every process and after every
    restart, so "redis" is granted only with a valid RAG_CACHE_KEY_SECRET; without one the answer is ("memory", "secret_missing" or "secret_invalid")
    and the in-process cache (random secret, as before) is used. Anything other than "redis" is the memory cache."""
    if (requested or "").strip().lower() != "redis":
        return "memory", None
    try:
        if secret_from_env(environ) is None:
            raise CacheSecretError("secret_missing", f"is not set (make one with: {HOW_TO_MAKE})")
    except CacheSecretError as error:
        logger.error("rag.cache redis_cache_not_started reason=%s detail=%s: using the in-memory cache", error.code, error)
        return "memory", error.code
    return "redis", None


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
        self._secret, self.secret_source = self._pick_secret(secret)
        self.prompts = dict(prompts) if prompts is not None else prompt_hashes(settings)
        self.embedding_tag, self.policy = embedding_tag, policy

    @staticmethod
    def _pick_secret(secret: Optional[bytes]) -> Tuple[bytes, str]:
        """(secret, where it came from): the argument, else RAG_CACHE_KEY_SECRET, else random bytes (the in-process cache's behaviour before
        this setting existed). A set-but-invalid variable is logged and ignored here; choose_cache_backend is what keeps Redis from starting on it."""
        if secret:
            return secret, "argument"
        try:
            configured = secret_from_env()
        except CacheSecretError as error:
            logger.error("rag.cache key_secret_ignored reason=%s detail=%s: using a random per-process secret", error.code, error)
            configured = None
        if configured is not None:
            return configured, "environment"
        return os.urandom(32), "random"

    def configuration(self) -> Dict[str, Any]:
        """Every setting that can change a result: all of RagSettings except the operations block (cache, tracing, metrics)."""
        from app.rag.verification.answer_writer import enabled as claude_wording_on  # late import: the wording step is configured by RAG_CLAUDE_WRITES_ANSWER
        return {"settings": self.settings.model_dump(mode="json", exclude={"ops"}), "prompts": dict(sorted(self.prompts.items())),
                "embedding_tag": self.embedding_tag(), "access_policy": self.policy(), "contract": API_CONTRACT_VERSION, "format": CACHE_FORMAT,
                "answer_wording": claude_wording_on()}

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
