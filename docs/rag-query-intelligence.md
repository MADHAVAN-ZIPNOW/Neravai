# RAG query intelligence (Phase A4)

A4 sits in front of the A3 answer path. It understands the question, adds safe extra search queries, extracts safe metadata filters, and
decides in code whether the evidence is good enough before Gemma is asked to answer. It never replaces A3 and never weakens its checks.
Thresholds are UNTUNED until 15 lawyer-approved golden questions exist.

## Pipeline

`understand -> rewrite -> plan -> retrieve -> fusion -> diversity -> sufficiency -> refine -> context -> generate -> verify`
(decomposition, when on, runs this whole pipeline once per sub-question and combines the verified sub-answers).

| Stage | Code (`app/rag/query/`) | Default |
|---|---|---|
| understand | `understanding.py`, `language.py`, `entities.py`, `filters.py`, `understand_stage.py` | on |
| rewrite (rules) | `rewrite.py`, `vocabulary.py`, `safety.py`, `rewrite_stage.py` | on |
| rewrite / translate (model) | `llm.py`, prompt `prompts/query_intelligence/v1` | off |
| plan | `planner.py` | on |
| sufficiency | `sufficiency.py`, `sufficiency_stage.py` | on |
| refine (one round) | `refine_stage.py` | off |
| multi-query | `multi_query.py` | off |
| decomposition | `decompose.py`, `service.py` | off |

## What each step does

- **Understanding** (rules, English/Tamil/mixed): language (`english`, `tamil`, `mixed` = at least a quarter of the words in the other script,
  `unknown` = no letters), question type, entities, and flags: legal advice requested, ambiguous, general-law question, compound question.
  The original question is never changed and stays in `RagRequest`.
- **Filters**: only certain entities become filters, and only for the `metadata_*` searches: one explicit case number, court, document type
  (only "petitions", not "the petition"), requested document language, and a whole-year range only for a request to list documents. A date
  is never a filter. A field the caller set is never touched, and the planner merges the extracted filters UNDER the caller's filters and
  AccessScope (`merge_filters`), so an extracted filter can only narrow a search.
- **Rewriting**: deterministic clean-up (filler, fixed abbreviation list, fixed misspelling list, Tamil digits, Latin-Tamil splits). A case-number
  prefix is never expanded. The rewrite is an EXTRA query: q0 is always the original question, and the answer prompt always gets the original.
  The model rewrite and Tamil/English translation are off by default (no translation until evaluation shows it helps retrieval).
- **Safety check** (`safety.py`, every generated query): rejected if empty, too long, contains markers or JSON, adds a number, case number,
  court, section, statute or party, asks for advice, or adds a judgment word ("valid", "dismissed" ...). A rewrite must also keep every
  identifier of the question. Rejected suggestions are counted, never logged.
- **Sufficiency** (code decides; see the rule table in `sufficiency.py`): `insufficient` (nothing, or nothing relevant), `needs_refinement`
  (the named case number, date or section is missing), `conflicting` (two documents give different dates or amounts in sentences about the
  question), `sufficient`. Insufficient or needs_refinement ends in the A3 refusal unless refinement is on. Confidence never compensates.
- **Conflicts**: when the code finds one, the verify stage makes the answer status `conflicting`, adds the "sources disagree" notice and cites
  both conflicting sentences (each re-checked: in the prompt, visible to this user, live, found word for word), even if Gemma quoted one side.
- **Advice**: if the question asks for legal advice and Gemma refuses with "not in sources", the refusal is labelled "advice not permitted".
- **Refinement**: one round at most (hard limit in code), only if time (`RAG_QI_MAX_QUERY_TIME_MS`), retrieval calls
  (`RAG_QI_MAX_RETRIEVAL_CALLS`) and model tokens (`RAG_QI_MAX_LLM_TOKENS`) allow. It adds checked queries (the named identifiers, the content
  words, model suggestions), or broadens by dropping only the EXTRACTED filters when nothing relevant was found; fusion re-checks scope and live
  version. Still weak afterwards: refusal.
- **Multi-query**: only for timeline, comparative, procedural, document-lookup or long questions; at most `RAG_QI_MULTI_QUERY_MAX` (3).
- **Decomposition**: only compound questions; at most `RAG_QI_DECOMPOSITION_MAX` (3) sub-questions from the question's own words (or model
  proposals, checked). Each sub-question runs the full pipeline; the combined answer holds only the sub-question, verified claims with
  renumbered markers, or a fixed refusal sentence. Partial means low confidence.

## Settings (`RAG_QI_*`, plus `RAG_REFINEMENT_ENABLED`)

`UNDERSTANDING_ENABLED` (true), `EXTRACTION_ENABLED` (true), `REWRITE_ENABLED` (true), `LLM_ENABLED` (false), `TRANSLATE_ENABLED` (false, needs
LLM), `SUFFICIENCY_ENABLED` (true), `MIN_RELEVANT_CHUNKS` (1), `MULTI_QUERY_ENABLED` (false), `MULTI_QUERY_MAX` (3), `DECOMPOSITION_ENABLED`
(false), `DECOMPOSITION_MAX` (3), `MAX_RETRIEVAL_CALLS` (24), `MAX_QUERY_TIME_MS` (20000), `MAX_LLM_TOKENS` (2000), `LLM_MAX_OUTPUT_TOKENS`
(200), `LLM_TIMEOUT_S` (60), `PROMPT_VERSION` (v1). `RAG_REFINEMENT_ENABLED` is now false by default and `RAG_MAX_REFINEMENTS` is capped at 1.
Relevance uses the existing `RAG_MIN_TERM_COVERAGE` (0.5) and `RAG_MIN_DENSE_SIMILARITY` (0.8).

## Prompts

`prompts/query_intelligence/v1/` (system, user, manifest with four task texts: rewrite, translate, multi_query, decompose). The question alone is
sent, never document text, between per-request markers, neutralised; the reply is a JSON schema (`status`, `queries`). Version and hash are in
the `rewrite` stage trace (`prompt=v1:<hash>`). `tests/test_query_rewrite.py` pins the required rules.

## Logging

Traces and logs hold names and codes only: `understand` (language, type, flags, filter names applied and skipped), `rewrite` (method, counts,
prompt id), `sufficiency` (decision, reason), `refine` (rounds, decision, retrieval calls). Never a question, rewrite, entity value, chunk or answer.

## Known limits

- Relevance is lexical (word forms) or the dense score; an English question over Tamil-only evidence relies on the untuned 0.8 dense threshold.
- Conflict detection covers dates (timeline questions) and amounts only, across different documents; other contradictions are not detected.
- Rules for question type, advice and entities are English/Tamil keyword patterns, not a model; Tamil coverage is narrower than English.
- Decomposition runs Gemma once per sub-question (slow on this machine); it is off by default.
