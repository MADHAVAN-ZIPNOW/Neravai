"""KG settings: typed, validated, read from KG_* / NEO4J_* environment variables each time (so tests can change them).

Both feature flags default to OFF. With them off the application behaves exactly as it did before the KG existed.
  KG_ENABLED        RAG may use the graph as a secondary evidence source (not wired in yet; Phase D).
  KG_GRAPH_ENABLED  the graph may be written to (ingestion; Phase B).
The search settings (timeout, depth, chunk caps, confidence, fusion weight, breaker) are validated now and read by Phase C and D.
The Neo4j password is never part of these settings: it is read only by the driver and never shown or logged.
"""
import os
import re
from dataclasses import dataclass
from typing import Callable, Mapping, Optional

TRUE = ("1", "true", "yes", "on")
FALSE = ("0", "false", "no", "off", "")
ENV_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
URI = re.compile(r"^(bolt|neo4j)(\+s|\+ssc)?://[^\s/@]+(:\d{1,5})?$")


class KgSettingsError(ValueError):
    """One or more KG variables are invalid. The message names every bad variable and never shows a secret."""


@dataclass(frozen=True)
class KgSettings:
    enabled: bool = False
    graph_enabled: bool = False
    kg_env: str = "dev"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    database: str = "neo4j"
    connect_timeout: float = 10.0
    tx_retry_seconds: float = 30.0
    timeout_ms: int = 800             # total budget of one KG search; must stay well under RAG_SEARCH_TIMEOUT_MS (1200) so a slow graph never marks RAG degraded
    max_depth: int = 2                # the hard cap on hops; a search mode can only be lower (fast 1, standard 2, deep 3)
    search_mode: str = "auto"         # auto | fast | standard | deep
    deep_enabled: bool = False        # DEEP (3 hops, 8 chunks) is used only when this is on
    max_breadth: int = 50             # edges read per hop
    max_nodes: int = 200              # entities visited in one search
    max_paths: int = 100              # paths kept in one search
    max_chunks: int = 5
    rate_limit_per_min: int = 0       # KG searches per minute for the whole process; 0 = no limit (over the limit: normal RAG, no graph)
    retries: int = 1                  # extra attempts after a transient Neo4j failure, inside the time budget, with exponential backoff
    protect_top: int = 3              # the top dense/BM25 results the graph can never reorder or get ahead of
    max_kg_only_chunks: int = 1
    min_confidence: float = 0.7
    fusion_weight: float = 0.2
    breaker_failure_threshold: int = 3
    breaker_reset_seconds: float = 30.0


def _flag(raw: str) -> bool:
    value = raw.strip().lower()
    if value in TRUE:
        return True
    if value in FALSE:
        return False
    raise ValueError("expected 1/0, true/false, yes/no or on/off")


def _bounded(cast: Callable, low, high, low_open: bool = False) -> Callable:
    """A number between low and high (low excluded when low_open)."""
    def parse(raw: str):
        value = cast(raw.strip())
        too_low = value <= low if low_open else value < low
        if value != value or too_low or value > high:
            raise ValueError(f"must be {'above' if low_open else 'at least'} {low} and at most {high}")
        return value
    return parse


def _env_name(raw: str) -> str:
    value = raw.strip().lower()
    if not ENV_NAME.match(value):
        raise ValueError("must be 1-32 characters: lowercase letters, digits, '_' or '-', starting with a letter")
    return value


def _mode(raw: str) -> str:
    value = raw.strip().lower()
    if value not in ("auto", "fast", "standard", "deep"):
        raise ValueError("must be auto, fast, standard or deep")
    return value


def _text(raw: str) -> str:
    value = raw.strip()
    if not value:
        raise ValueError("must not be empty")
    return value


def _uri(raw: str) -> str:
    value = raw.strip()
    if not URI.match(value):
        raise ValueError("must look like bolt://host:7687 (no user name or password inside)")
    return value


# field name -> (environment variable, parser)
FIELDS = {
    "enabled": ("KG_ENABLED", _flag),
    "graph_enabled": ("KG_GRAPH_ENABLED", _flag),
    "kg_env": ("KG_ENV", _env_name),
    "neo4j_uri": ("NEO4J_URI", _uri),
    "neo4j_user": ("NEO4J_USER", _text),
    "database": ("NEO4J_DATABASE", _text),
    "connect_timeout": ("NEO4J_CONNECT_TIMEOUT", _bounded(float, 0, 300, low_open=True)),
    "tx_retry_seconds": ("NEO4J_TX_RETRY_SECONDS", _bounded(float, 0, 600)),
    "timeout_ms": ("KG_TIMEOUT_MS", _bounded(int, 50, 60000)),
    "max_depth": ("KG_MAX_DEPTH", _bounded(int, 1, 3)),
    "search_mode": ("KG_SEARCH_MODE", _mode),
    "deep_enabled": ("KG_DEEP_ENABLED", _flag),
    "max_breadth": ("KG_MAX_BREADTH", _bounded(int, 5, 500)),
    "max_nodes": ("KG_MAX_NODES", _bounded(int, 10, 5000)),
    "max_paths": ("KG_MAX_PATHS", _bounded(int, 10, 2000)),
    "max_chunks": ("KG_MAX_CHUNKS", _bounded(int, 1, 20)),
    "rate_limit_per_min": ("KG_RATE_LIMIT_PER_MIN", _bounded(int, 0, 1_000_000)),
    "retries": ("KG_RETRIES", _bounded(int, 0, 3)),
    "protect_top": ("KG_PROTECT_TOP", _bounded(int, 0, 20)),
    "max_kg_only_chunks": ("KG_MAX_KG_ONLY_CHUNKS", _bounded(int, 0, 5)),
    "min_confidence": ("KG_MIN_CONFIDENCE", _bounded(float, 0, 1)),
    "fusion_weight": ("KG_FUSION_WEIGHT", _bounded(float, 0, 1, low_open=True)),
    "breaker_failure_threshold": ("KG_BREAKER_FAILURES", _bounded(int, 1, 100)),
    "breaker_reset_seconds": ("KG_BREAKER_RESET_SECONDS", _bounded(float, 1, 3600)),
}


def load(environ: Optional[Mapping[str, str]] = None) -> KgSettings:
    """Read the settings. Unset or blank variables keep their defaults (flags OFF). Raises KgSettingsError naming every bad variable."""
    environ = os.environ if environ is None else environ
    values, problems = {}, []
    for name, (variable, parse) in FIELDS.items():
        raw = environ.get(variable)
        if raw is None or raw.strip() == "":
            continue
        try:
            values[name] = parse(raw)
        except (ValueError, TypeError) as error:
            problems.append(f"{variable}: {error}")
    if problems:
        raise KgSettingsError("; ".join(problems))
    return KgSettings(**values)


def password(environ: Optional[Mapping[str, str]] = None) -> str:
    """The Neo4j password. Used only by the driver; never put it in a log, a response or an exception."""
    return (os.environ if environ is None else environ).get("NEO4J_PASSWORD") or ""
