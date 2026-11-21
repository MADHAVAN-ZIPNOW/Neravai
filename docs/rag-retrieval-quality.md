# RAG retrieval quality (Phase A5)

A5 improves the evidence that reaches the existing A3 answer path. It never replaces A3 or A4 and never weakens their checks.
Thresholds are UNTUNED until lawyer-approved golden questions exist.

## Pipeline

`... sufficiency -> refine -> rerank -> evidence_diversity -> expansion -> context (table rendering / compression) -> generate -> verify`

| Feature | Code (`app/rag/quality/`) | Default | Why |
|---|---|---|---|
| Evaluation harness | `eval/` (corpus, scenarios, seed, embedders, simulated, metrics, runner, report) | tool | baseline and comparisons |
| Near-duplicate removal, section cap | `diversity.py`, `textsim.py`, `stages.py` | **on** | no loss in the evaluation; second line behind fusion's own dedupe |
| Neighbour / parent-section expansion | `neighbors.py`, `expansion.py`, `stages.py` | off | no measurable gain on the seed corpus |
| Table-aware context | `tables.py`, `prepare.py` | off | saves tokens, needs real-document evidence before enabling |
| Compression | `compression.py`, `sentences.py`, `prepare.py` | off | small saving on the seed corpus; enable only after real evaluation |
| Reranker | `rerank.py`, `rerank_stage.py` | off | see the decision below |
| Order that sticks | `ordering.py` | always | later sorting by `adjusted_score` used to undo a chosen order |

## Rules that hold in every path

- **Scope and live versions**: expansion fetches neighbours with the caller's filters, the AccessScope, the live tag and ACTIVE version in SQL,
  only from the anchor's own version, and re-checks scope and version in code. The reranker only permutes the candidates it was given (a
  non-permutation falls back). Table rendering and compression only re-present a candidate's own text. The A3 citation check re-verifies every
  cited chunk in the database at answer time.
- **Traceability**: every evidence item keeps its chunk id, document, version, pages and section, and carries the ORIGINAL chunk text. Grounding
  now requires every quote to be in what the model saw AND in the original chunk, so a code note (`[TABLE ...]`, `[...]`) or text joined across a
  compression gap can never support a claim. For a rendered table, the numbers of a claim must come from the quoted row itself (no mixing
  cells across rows).
- **Conflicts**: conflicting chunks are never dropped by diversity, never moved down by the reranker, never compressed away.
- **Failure**: diversity, expansion and reranking are optional stages: a failure marks the answer degraded and keeps the prior evidence.
  The reranker has a timeout (`RAG_QUALITY_RERANK_TIMEOUT_MS`), a circuit breaker, output validation and its own worker; its model warms up
  in the background. Compression returns the original text on any doubt.
- **Logs**: counts and codes only (`near_duplicates=`, `section_capped=`, `neighbors=`, `model=`, `fallback=`).

## Settings (`RAG_QUALITY_*`, plus `RAG_RERANK_ENABLED`)

`DIVERSITY_ENABLED` (true), `NEAR_DUPLICATE_THRESHOLD` (0.8), `MAX_CHUNKS_PER_SECTION` (2), `NEIGHBOR_EXPANSION_ENABLED` (false),
`NEIGHBOR_WINDOW` (1), `NEIGHBOR_ANCHORS` (2), `NEIGHBOR_MIN_COVERAGE` (0.34), `PARENT_SECTION_ENABLED` (false), `PARENT_SECTION_MAX` (3),
`TABLE_CONTEXT_ENABLED` (false), `TABLE_MAX_ROWS` (12), `COMPRESSION_ENABLED` (false), `COMPRESSION_MIN_SENTENCES` (3),
`RERANK_MODEL` (`/models/mmarco-mMiniLMv2-L12-H384-v1`, or `heuristic`), `RERANK_TOP_N` (20), `RERANK_TIMEOUT_MS` (3000), `RERANK_MAX_CHARS` (1500);
`RAG_RERANK_ENABLED` (false). No new prompts: A5 uses no model for compression or presentation.

## Evaluation

`python -m app.rag.quality.eval --admin-url <throwaway server>/postgres --embedder e5|hash --model simulated|gemma` creates its own database,
loads the INVENTED corpus (`eval/corpus.py`: near-duplicate copy, neighbours, small and large tables, a date conflict, a Tamil notice, a distractor,
an injection, another client, a pending version, a staged copy) and runs 14 author-labelled scenarios (English, Tamil, mixed, timeline, table,
conflict, insufficient). Reports: `docs/reports/retrieval-quality*.md|json` (counts and chunk keys only).

Levels: unit/integration tests (pytest) | seed-document smoke test (these reports) | real retrieval evaluation (not run) | lawyer golden questions
(not run). Nothing on the invented corpus is a claim about real-world quality. The evaluation uses an evidence cap of 4 sources so that selection
matters on a tiny corpus.

## Table-aware context: kept OFF (evidence from real Gemma)

With the simulated model, table rendering cut table-question tokens by about 38% with no evidence lost. With real Gemma (report
`retrieval-quality-gemma`), the large-table question that the baseline answered correctly failed with table rendering: Gemma built its own
"label | cell" quotes ("Survey No | 117 | Sugarcane") and even a claim joining two tables. The exact-quote and row checks rejected every one of
them (nothing false reached the answer), but the answer was lost. Rendering stays available and tested; enabling it needs an answer-prompt
change that tells the model to quote whole row lines (an A3 prompt version, out of A5's scope) and a re-test.

## Reranker decision: DISABLED

On the seed corpus with real e5 embeddings, mmarco-mMiniLMv2 raised precision 0.339 -> 0.357 and recall 0.905 -> 0.929 and cut evidence tokens by
13%, but every gain came from English timeline questions; Tamil, mixed, table, conflict and insufficient questions were unchanged. bge-reranker-v2-m3
gave the same quality at about 9 s per question (mmarco about 0.8 s, both CPU). That is one narrow improvement on 14 invented scenarios, and the
approved plan requires 30 lawyer-approved golden questions before a reranker may be enabled by default. mmarco is the candidate to re-test then.
