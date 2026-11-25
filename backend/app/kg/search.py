"""KG search: finds EVIDENCE CHUNKS through the graph. It returns chunks that RAG can retrieve and cite, never graph facts.

How it works (every step bounded):
  1. language + mode      FAST (1 hop, 3 chunks) / STANDARD (2 hops, 5) / DEEP (3 hops, 8, only when KG_DEEP_ENABLED is on), chosen from the query.
  2. entity linking       query word n-grams -> the SAME normalisation, alias table and deterministic ids as ingestion -> entities that exist in the
                          graph (exact / normalized / alias; a conservative fuzzy tier for concepts and topics only). Nothing linked -> empty result.
  3. traversal            hop by hop from the linked entities. Every Cypher statement is parameterized and filters by the caller's AccessScope on the
                          relationship AND the chunk BEFORE it walks (access_cypher); only listed relationship types, confidence above the minimum, active
                          status, at most `max_breadth` edges per hop, `max_nodes` entities and `max_paths` paths in total.
  4. access again         every returned row is re-checked in Python with the existing AccessScope (filter_allowed); unreadable metadata is dropped.
  5. retrievable chunks   every evidence chunk of a path (the final chunk AND the evidence chunk of each hop) must be live in PostgreSQL (ACTIVE version,
                          live tag), inside the AccessScope, and unchanged since extraction (same content hash). A path with any chunk that fails is dropped.
  6. scoring              relevance x relationship weight x confidence x length penalty (x0.8 if uncertain); chunks are ranked, not paths; a chunk
                          reached by several paths gains only a little from the extra ones.
Nothing here raises into RAG: Neo4j down, slow, an open circuit breaker or bad settings give an empty result with a warning code.
Entity and relationship NAMES are never returned: paths show labels and relationship types only. Evidence quotes are untrusted text; the RAG retriever
passes on chunk ids only."""
import logging
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from app.kg import extraction_schema as contract
from app.kg import metrics as kg_metrics
from app.kg import normalize, settings as kg_settings
from app.kg.access import KgAccess, KgAccessError, access_cypher, filter_allowed
from app.kg.graphstore import driver as graph_driver
from app.kg.graphstore import schema
from app.kg.language import detect_language
from app.kg.resolve import entity_id
from app.search.access import AccessScope
from app.search.rows import ACTIVE_VERSION_JOIN, LIVE_CHUNK, live_params
from app.search.access import access_sql

log = logging.getLogger("kg.search")
MODES: Dict[str, Tuple[int, int]] = {"fast": (1, 3), "standard": (2, 5), "deep": (3, 8)}        # (max hops, max chunks)
ENTITY_EDGE_TYPES = ("HAS_SECTION", "INTERPRETS", "DECIDED", "GOVERNS", "AMENDS")
CHUNK_EDGE_TYPES = ("DEFINED_BY", "DEFINED_IN", "CITED_BY", "COVERED_BY", "MENTIONED_IN")
CHUNK_LINK_TYPES = ("SUPPORTS", "CONFLICTS_WITH")
# How much a relationship type says about answering the question (direct definition and interpretation highest, a bare mention lowest).
RELATION_WEIGHT = {"DEFINED_BY": 1.0, "DEFINED_IN": 1.0, "INTERPRETS": 0.95, "AMENDS": 0.95, "CITED_BY": 0.9, "HAS_SECTION": 0.8, "GOVERNS": 0.8,
                   "SUPPORTS": 0.7, "CONFLICTS_WITH": 0.7, "COVERED_BY": 0.6, "DECIDED": 0.6, "MENTIONED_IN": 0.5}
LINK_WEIGHT = {"exact": 1.0, "normalized": 0.95, "alias": 0.9, "fuzzy": 0.7}
HOP_PENALTY = 0.6               # score x 0.6 for every hop after the first
UNCERTAIN_FACTOR = 0.8
EXTRA_PATH_FACTOR = 0.3         # a further path to a chunk already reached adds only this share of its own score
MAX_NGRAM_WORDS = 6
MAX_QUERY_WORDS = 60
MAX_LINK_IDS = 600
FUZZY_LABELS = ("LegalConcept", "Topic", "Definition")
COMPLEX = re.compile(r"amend|interpret|overrul|conflict|contradict|inconsisten|repeal|supersed|prevail|திருத்த|விளக்க|முரண்|ரத்து", re.I)
DIRECT = re.compile(r"\b(what is|what does|define|definition|meaning of)\b|என்றால்|என்ன", re.I)
TANGLISH = re.compile(r"\b(illai|enna|ennanu|chattam|sattam|pirivu|neethimandram|nithimandram|vazhakku|thirumana|vivagarathu|mel ?muraiyeedu|"
                      r"maanavar|panam|kuzhandhai|manaivi|kanavar)\b", re.I)
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@dataclass(frozen=True)
class KgChunk:
    chunk_id: int
    document_id: int
    source_id: str
    score: float
    graph_path: Tuple[str, ...]
    evidence_quote: str
    char_start: Optional[int]
    char_end: Optional[int]
    confidence: float
    access_scope: str
    live_version: bool
    reason: str


@dataclass
class KgSearchResult:
    query_language: str = "en"
    search_mode: str = "standard"
    matched_entities: List[Dict[str, Any]] = field(default_factory=list)
    paths: List[Dict[str, Any]] = field(default_factory=list)
    chunks: List[KgChunk] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    visited_entities: int = 0
    elapsed_ms: float = 0.0

    def to_dict(self, query: str = "") -> Dict[str, Any]:
        return {"query": query, "language": self.query_language, "search_mode": self.search_mode, "matched_entities": self.matched_entities,
                "paths": self.paths, "chunks": [vars(c) | {"graph_path": list(c.graph_path)} for c in self.chunks], "warnings": self.warnings}


@dataclass
class _Edge:
    hop: int
    chunk_id: int
    rel_type: str
    confidence: float
    quote: str
    start: Optional[int]
    end: Optional[int]
    uncertain: bool
    kind: str                    # Entity (a hop between entities) | Chunk (the final hop to an evidence chunk)
    target_label: str = "Chunk"


@dataclass
class _Path:
    root_entity: str
    link: str
    edges: List[_Edge]
    final_chunk: int
    final_row: Dict[str, Any]
    labels: List[str]


def clean_text(text: Any, limit: int = 300) -> str:
    return CONTROL.sub("", str(text or ""))[:limit]


def _query_object(text: str, timeout_s: float) -> Any:
    try:
        from neo4j import Query
        return Query(text, timeout=timeout_s)
    except ImportError:                       # unit tests without the driver
        return text


def detect_query_language(query: str) -> Tuple[str, List[str]]:
    language, warnings = detect_language(query), []
    if language == "en" and TANGLISH.search(query):
        language, warnings = "mixed", ["transliterated_tamil_detected"]
    return language, warnings


def choose_mode(query: str, linked: int, config: kg_settings.KgSettings, warnings: List[str]) -> str:
    wanted = config.search_mode
    if wanted == "auto":
        if COMPLEX.search(query) or linked >= 3:
            wanted = "deep"
        elif DIRECT.search(query) and linked <= 1 and len(query.split()) <= 8:
            wanted = "fast"
        else:
            wanted = "standard"
    if wanted == "deep" and not config.deep_enabled:
        warnings.append("deep_mode_disabled")
        wanted = "standard"
    return wanted


def ngrams(query: str) -> List[str]:
    words = [w for w in CONTROL.sub(" ", query).split() if w.strip(" ,;:.?!\"'")][:MAX_QUERY_WORDS]
    words = [w.strip(" ,;:?!\"'") for w in words]
    out: List[str] = []
    for n in range(MAX_NGRAM_WORDS, 0, -1):
        for i in range(0, len(words) - n + 1):
            out.append(" ".join(words[i:i + n]))
    return out


class KgDeadline(Exception):
    """The search's total time budget (KG_TIMEOUT_MS) is used up."""


class KgSearcher:
    def __init__(self, driver: Any = None, config: Optional[kg_settings.KgSettings] = None, breaker: Any = None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
        self.driver, self._config, self.breaker, self.clock, self.sleep = driver, config, breaker, clock, sleep
        self._bucket_lock = threading.Lock()
        self._tokens, self._refilled = 0.0, 0.0

    # ---- public --------------------------------------------------------------------------------------------------------------------
    def search(self, conn: Any, query: str, scope: Optional[AccessScope], mode: Optional[str] = None) -> KgSearchResult:
        """Never raises. An empty result (with warning codes) means: carry on with normal RAG."""
        result = self._search(conn, query, scope, mode)
        kg_metrics.record_search(result)
        log.info("kg.search mode=%s lang=%s chunks=%d warnings=%s ms=%.1f", result.search_mode, result.query_language, len(result.chunks),
                 ",".join(result.warnings) or "-", result.elapsed_ms)           # codes and exception type names only; never the question, names, quotes or ids
        return result

    def _allow(self, per_minute: int) -> bool:
        """A token bucket for the whole process: `per_minute` searches a minute; 0 means unlimited."""
        if per_minute <= 0:
            return True
        with self._bucket_lock:
            now = self.clock()
            self._tokens = min(float(per_minute), self._tokens + (now - self._refilled) * per_minute / 60.0) if self._refilled else float(per_minute)
            self._refilled = now
            if self._tokens < 1.0:
                return False
            self._tokens -= 1.0
            return True

    def _search(self, conn: Any, query: str, scope: Optional[AccessScope], mode: Optional[str] = None) -> KgSearchResult:
        started = self.clock()
        result = KgSearchResult()
        try:
            config = self._config or kg_settings.load()
        except kg_settings.KgSettingsError:
            result.warnings.append("kg_settings_invalid")
            return result
        result.query_language, language_warnings = detect_query_language(query)
        result.warnings += language_warnings
        if scope is None or (not scope.unrestricted and scope.denies_everything):
            result.warnings.append("no_access_scope")                       # fail closed: nothing is searched without an allowing scope
            return result
        if self.breaker is not None and not self.breaker.allow():
            result.warnings.append("kg_circuit_open")
            return result
        if not self._allow(config.rate_limit_per_min):
            result.warnings.append("kg_rate_limited")
            return result
        deadline = started + config.timeout_ms / 1000.0                       # one time budget for the whole search, retries included
        base_warnings = len(result.warnings)
        for attempt in range(config.retries + 1):
            try:
                self._run(conn, query, scope, config, mode, result, deadline)
                if self.breaker is not None:
                    self.breaker.record_success()
                break
            except graph_driver.GraphUnavailable as error:
                backoff = 0.05 * (2 ** attempt)
                if attempt < config.retries and deadline - self.clock() > backoff + 0.15:      # transient: wait a little and try again, if time remains
                    self.sleep(backoff)
                    del result.warnings[base_warnings:]
                    continue
                self._fail(result, error.code, error.code)
                break
            except Exception as error:  # noqa: BLE001 - whatever goes wrong, RAG continues without the graph; only a code is kept
                self._fail(result, "kg_error", f"kg_error:{type(error).__name__}")
                break
        result.elapsed_ms = (self.clock() - started) * 1000
        return result

    def _fail(self, result: KgSearchResult, breaker_code: str, warning: str) -> None:
        result.chunks, result.paths, result.matched_entities = [], [], []
        result.warnings.append(warning)
        if self.breaker is not None:
            self.breaker.record_failure(breaker_code)

    # ---- the search ----------------------------------------------------------------------------------------------------------------
    def _run(self, conn: Any, query: str, scope: AccessScope, config: kg_settings.KgSettings, mode: Optional[str], result: KgSearchResult,
             deadline: float) -> None:
        with graph_driver.session(self.driver) as session:
            links = self._link_entities(session, query, config, deadline)
            if not links:
                result.warnings.append("no_entity_linked")
                return
            mode = mode or choose_mode(query, len(links), config, result.warnings)
            result.search_mode = mode
            max_hops, max_chunks = MODES[mode]
            max_hops, max_chunks = min(max_hops, config.max_depth), min(max_chunks, config.max_chunks if mode != "deep" else max(config.max_chunks, max_chunks))
            paths = self._traverse(session, links, scope, config, max_hops, deadline, result)
        if not paths:
            result.warnings.append("no_evidence_path")
            return
        self._finish(conn, paths, scope, max_chunks, result)

    def _link_entities(self, session: Any, query: str, config: kg_settings.KgSettings, deadline: float) -> Dict[str, Tuple[str, str]]:
        """{entity id: (match kind, label)}. The ids are computed with the ingestion rules, so only entities that really exist can match."""
        env, candidates = config.kg_env, {}
        for surface in ngrams(query):
            for label in contract.ENTITY_TYPES:
                key = normalize.canonical_key(label, surface)
                if len(key) < 2:
                    continue
                kind = "alias" if key != normalize.normalize_name(surface, label) else "normalized"
                found = candidates.setdefault(entity_id(env, label, key), [kind, set()])
                found[1].add(surface)
                if kind == "normalized":
                    found[0] = "normalized"            # the closer kind wins when several word groups reach the same entity
                if len(candidates) >= MAX_LINK_IDS:
                    break
        linked: Dict[str, Tuple[str, str]] = {}
        if candidates:
            rows = self._read(session, "MATCH (e:Entity) WHERE e.id IN $ids AND e.kg_env = $env AND e.status = 'active' "
                                       "RETURN e.id AS id, e.name_variants AS variants, [l IN labels(e) WHERE l <> 'Entity'][0] AS label", {"ids": list(candidates), "env": env}, deadline)
            for row in rows:
                kind, surfaces = candidates[row["id"]]
                linked[row["id"]] = ("exact" if surfaces & set(row["variants"] or []) else kind, row["label"] or "Entity")
        if linked:
            return linked
        # conservative fuzzy tier (only when nothing linked exactly): concepts, topics and definitions, same script and digits, very high similarity
        import difflib
        for label in FUZZY_LABELS:
            rows = self._read(session, f"MATCH (e:Entity:{schema.check_name(label, schema.ENTITY_LABELS)}) WHERE e.kg_env = $env AND e.status = 'active' "
                                       "RETURN e.id AS id, e.canonical_name AS name LIMIT 300", {"env": env}, deadline)
            for row in rows:
                other = normalize.normalize_name(row["name"] or "", label)
                for surface in ngrams(query):
                    probe = normalize.normalize_name(surface, label)
                    if probe and other and normalize.digits_of(probe) == normalize.digits_of(other) and \
                            difflib.SequenceMatcher(None, probe, other).ratio() >= normalize.FUZZY_MERGE_RATIO:
                        linked.setdefault(row["id"], ("fuzzy", label))
        return linked

    def _read(self, session: Any, text: str, params: Dict[str, Any], deadline: float) -> List[Any]:
        """One parameterized statement with whatever is left of the search's total time budget as its transaction timeout."""
        remaining = deadline - self.clock()
        if remaining <= 0.005:
            raise KgDeadline("kg time budget used up")
        return list(session.run(_query_object(text, remaining), params))

    def _traverse(self, session: Any, links: Dict[str, Tuple[str, str]], scope: AccessScope, config: kg_settings.KgSettings, max_hops: int,
                  deadline: float, result: KgSearchResult) -> List[_Path]:
        env = config.kg_env
        r_clause, access_params = access_cypher(scope, "r")
        c_clause, _same = access_cypher(scope, "c")
        base = {"env": env, "min_conf": config.min_confidence, "limit": config.max_breadth, **access_params}
        paths: List[_Path] = []
        visited = dict.fromkeys(links)
        frontier: Dict[str, Tuple[str, str, List[_Edge], List[str]]] = {i: (i, kind, [], [label]) for i, (kind, label) in links.items()}   # id -> (root, link, edges, labels)
        for level in range(max_hops):
            if deadline - self.clock() <= 0.005:
                result.warnings.append("kg_deadline_reached")
                break
            if not frontier:
                break
            ids = list(frontier)
            rows = self._read(session, (
                "MATCH (e:Entity)-[r]->(c:Chunk) WHERE e.id IN $ids AND type(r) IN $types AND r.kg_env = $env AND r.status = 'active' "
                f"AND r.confidence >= $min_conf AND c.kg_env = $env AND c.status = 'active'{r_clause}{c_clause} "
                "RETURN e.id AS entity_id, labels(e) AS labels, type(r) AS rel_type, r.confidence AS confidence, r.evidence_quote AS quote, "
                "r.char_start AS char_start, r.char_end AS char_end, r.uncertain AS uncertain, r.relationship_id AS relationship_id, "
                "r.document_id AS document_id, r.folder_path AS folder_path, r.case_numbers AS case_numbers, r.access_scope AS access_scope, "
                "r.workspace_id AS workspace_id, r.tenant_id AS tenant_id, c.chunk_id AS chunk_id, c.content_hash AS content_hash "
                "ORDER BY r.confidence DESC LIMIT $limit"),
                {**base, "ids": ids, "types": list(CHUNK_EDGE_TYPES)}, deadline)
            rows = [dict(row) if not isinstance(row, dict) else row for row in rows]
            allowed, _dropped = filter_allowed(rows, scope)                # the second access check, on what the graph returned
            for row in allowed:
                root, link, edges, labels = frontier[row["entity_id"]]
                edge = _Edge(level + 1, int(row["chunk_id"]), row["rel_type"], float(row["confidence"] or 0), clean_text(row["quote"]),
                             row["char_start"], row["char_end"], bool(row["uncertain"]), "Chunk")
                paths.append(_Path(root, link, edges + [edge], int(row["chunk_id"]), row, labels))
                if len(paths) >= config.max_paths:
                    result.warnings.append("kg_path_limit_reached")
                    return paths
            if level + 1 >= max_hops:
                break
            rows = self._read(session, (
                "MATCH (a:Entity)-[r]-(b:Entity) WHERE a.id IN $ids AND type(r) IN $types AND r.kg_env = $env AND r.status = 'active' "
                f"AND r.confidence >= $min_conf{r_clause} "
                "RETURN a.id AS a_id, b.id AS b_id, labels(b) AS b_labels, type(r) AS rel_type, r.confidence AS confidence, r.evidence_chunk_id AS chunk_id, "
                "r.evidence_quote AS quote, r.char_start AS char_start, r.char_end AS char_end, r.uncertain AS uncertain, "
                "r.document_id AS document_id, r.folder_path AS folder_path, r.case_numbers AS case_numbers, r.access_scope AS access_scope, "
                "r.workspace_id AS workspace_id, r.tenant_id AS tenant_id ORDER BY r.confidence DESC LIMIT $limit"),
                {**base, "ids": ids, "types": list(ENTITY_EDGE_TYPES)}, deadline)
            rows = [dict(row) if not isinstance(row, dict) else row for row in rows]
            allowed, _dropped = filter_allowed(rows, scope)
            nxt: Dict[str, Tuple[str, str, List[_Edge], List[str]]] = {}
            for row in allowed:
                if row["b_id"] in visited or len(visited) >= config.max_nodes:
                    if len(visited) >= config.max_nodes:
                        result.warnings.append("kg_node_limit_reached")
                    continue
                root, link, edges, labels = frontier[row["a_id"]]
                hop = _Edge(level + 1, int(row["chunk_id"]), row["rel_type"], float(row["confidence"] or 0), clean_text(row["quote"]),
                            row["char_start"], row["char_end"], bool(row["uncertain"]), "Entity", next((l for l in row["b_labels"] if l != "Entity"), "Entity"))
                visited[row["b_id"]] = None
                nxt[row["b_id"]] = (root, link, edges + [hop], labels + [hop.target_label])
            frontier = nxt
        return paths

    def _finish(self, conn: Any, paths: List[_Path], scope: AccessScope, max_chunks: int, result: KgSearchResult) -> None:
        """Keep only paths whose every evidence chunk is retrievable (live, in scope, unchanged); rank chunks; fill the result."""
        needed = {p.final_chunk for p in paths} | {e.chunk_id for p in paths for e in p.edges}
        live = verify_live_chunks(conn, needed, scope)
        scored: Dict[int, List[Tuple[float, _Path]]] = defaultdict(list)
        stale = 0
        for path in paths:
            if any(e.chunk_id not in live for e in path.edges) or live[path.final_chunk]["content_hash"] != (path.final_row.get("content_hash") or "").strip():
                stale += 1
                continue
            confidence = min(e.confidence for e in path.edges)
            score = LINK_WEIGHT[path.link] * min(RELATION_WEIGHT.get(e.rel_type, 0.5) for e in path.edges) * confidence * HOP_PENALTY ** (len(path.edges) - 1)
            if any(e.uncertain for e in path.edges):
                score *= UNCERTAIN_FACTOR
            scored[path.final_chunk].append((score, path))
        if stale:
            result.warnings.append("unretrievable_or_stale_paths_dropped")
        ranked: List[Tuple[float, int, _Path]] = []
        for chunk_id, items in scored.items():
            items.sort(key=lambda item: -item[0])
            best = items[0][0] + EXTRA_PATH_FACTOR * sum(s for s, _ in items[1:3])        # duplicate paths add little
            ranked.append((min(best, 1.0), chunk_id, items[0][1]))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        seen_entities = set()
        for score, chunk_id, path in ranked[:max_chunks]:
            final = path.edges[-1]
            info = live[chunk_id]
            kind_path = [path.labels[0]]
            for edge in path.edges[:-1]:
                kind_path += [edge.rel_type, edge.target_label]
            kind_path += [final.rel_type, "Chunk"]
            access = KgAccess.from_properties(path.final_row)
            result.chunks.append(KgChunk(chunk_id, info["document_id"], f"v{info['document_version_id']}", round(score, 4), tuple(kind_path), final.quote,
                                         final.start, final.end, round(min(e.confidence for e in path.edges), 3), access.access_scope, True,
                                         final.rel_type))
            result.paths.append({"path": kind_path, "score": round(score, 4), "reason": final.rel_type, "evidence_chunk_id": chunk_id,
                                 "evidence_quote": final.quote, "confidence": round(min(e.confidence for e in path.edges), 3)})
            seen_entities.add((path.labels[0], path.link))
        result.matched_entities = [{"label": label, "match": kind} for label, kind in sorted(seen_entities)]   # only entities with an accessible evidence chunk
        result.visited_entities = len({p.root_entity for p in paths})


def verify_live_chunks(conn: Any, chunk_ids: Iterable[int], scope: AccessScope) -> Dict[int, Dict[str, Any]]:
    """The chunks that can really be retrieved right now: ACTIVE version, live embedding tag, inside the scope. Anything else is absent."""
    ids = sorted({int(i) for i in chunk_ids})
    if not ids:
        return {}
    clause, params = access_sql(scope, "c")
    rows = conn.execute(f"SELECT c.id AS chunk_id, c.document_id, c.document_version_id, c.content_hash, c.metadata FROM document_chunks c "
                        f"{ACTIVE_VERSION_JOIN} WHERE {LIVE_CHUNK} AND c.id = ANY(%(ids)s){clause}", {**live_params(), **params, "ids": ids}).fetchall()
    live: Dict[int, Dict[str, Any]] = {}
    for row in rows:
        try:
            if not KgAccess.from_chunk(row["document_id"], row["metadata"]).allows(scope):
                continue
        except KgAccessError:
            continue
        live[row["chunk_id"]] = {"document_id": row["document_id"], "document_version_id": row["document_version_id"],
                                 "content_hash": (row["content_hash"] or "").strip()}
    return live
