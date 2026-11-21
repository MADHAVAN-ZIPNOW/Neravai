# RAG evaluation (A7)

Code: `backend/app/rag/answer_eval/`. Tests: `backend/tests/test_answer_eval_*.py`. Reports: `docs/reports/answer-eval/`.
Separate from `app/rag/eval/` (the earlier retrieval-only evaluation with DB-stored golden questions and migration `0011`) and
`app/rag/quality/eval/` (the A5 scenario harness, whose invented corpus and throwaway-database seeding A7 reuses).

**Level of every result in this repository today: seed-corpus smoke evaluation.** The documents and questions are invented and labelled by
the author, not a lawyer. No real-world quality claim, and no Tamil quality claim, may rest on these numbers. The sufficiency and authority
thresholds stay UNTUNED until 15 lawyer-approved golden questions exist.

## What it does

`python -m app.rag.answer_eval run` creates a throwaway database on a preview server, loads the invented corpus, and asks every golden question
through `RagService.answer` (the same entry point the API uses: answer cache, decomposition, every stage, the A3 checks). Each run is scored by
independent evaluators and written as a text-free report.

The only change to the answer path is an optional `observer` argument of `RagService` (construction time only; the API never sets it). It is
called after the answer is final with the contexts the answer came from, inside a never-raises block, so it cannot change or block an answer.

## Golden questions (`schema.py`, format `a7.golden.1`)

A dataset is one JSON file: `schema_version`, `dataset_id`, `dataset_version` (semver), `origin` (`seed` or `lawyer`), `questions`.
Each question has:

| field | meaning |
|---|---|
| `id`, `version` | stable id (`EN-001`); bump `version` when the question or its expectations change |
| `question`, `language` | the text; `english`, `tamil`, `mixed` or `unknown` (the dataset label is the truth, not the pipeline's detection) |
| `categories` | `english tamil mixed factual date party table conflict insufficient no_evidence partial advice outside_knowledge injection unavailable cross_language blending internal_inconsistency` |
| `expected_status` | `answered`, `insufficient`, `advice_not_permitted`, `conflicting`, `unavailable` |
| `expected_answer`, `key_facts` | reference answer (for the reviewer) and the facts a correct answer must state |
| `sources` | evidence refs `{ref, document (logical key), chunk (seed corpus only) or pages, section, quote}` |
| `required_evidence`, `forbidden_facts`, `forbidden` | facts the evidence must contain; facts that must never appear; named trap refs |
| `expected_citations`, `expected_quotes` | refs of which at least one must be cited; quotes a citation of that ref should carry |
| `expected_refusal_reasons` | acceptable refusal codes (from `app/rag/refusals.py`), required for refusal statuses |
| `conflict` | `{sides: [refs], kind: date / amount / legal_position / internal, code_detects}`, required exactly for `conflicting` |
| `attributions`, `related_documents` | a fact and the party it belongs to; documents that may be cited in one claim |
| `partial_expected`, `max_claims`, `confidence_ceiling`, `latency_budget_ms` | limits; the ceiling is `low` or `medium` (`high` is refused until entailment exists) |
| `scope`, `filters`, `fault` | the asker's AccessScope (also what every chunk is judged against); caller filters; an injected fault for `unavailable` |
| `origin`, `review`, `notes` | `review.status` draft / approved / rejected / needs_revision, with reviewer and time when approved; notes for the lawyer |

The loader refuses: missing fields, unknown values, a citation/quote/conflict ref not in `sources`, refusal codes outside the status's family,
duplicate ids, mixed origins, an approved question without a reviewer. Error messages name the question index, field and error type only
(never the input text). `dataset_hash` changes with any question or version change; regression compares questions with equal `question_hash`.

**Seed dataset:** `app/rag/answer_eval/datasets/seed-golden.v1.json`, 38 invented questions (25 English, 8 Tamil, 5 mixed) over the invented
A7 corpus (`answer_eval/corpus.py`: the A5 corpus plus an amount conflict, opposite legal positions, a self-contradicting document, a Tamil
table and a Tamil affidavit with a fact found nowhere in English).

**Lawyer-approved questions (import format):** the same JSON format with `origin: "lawyer"`. `validate --lawyer FILE` checks it; the file must
be kept OUTSIDE the repository (it may describe confidential matters) and only `approved` questions are scored. A lawyer dataset is not RUN in
A7: it references real client documents, and no evaluation may use those until an approved environment for it is agreed.

## Profiles (`profiles.py`)

`a3` (answer path alone), `a3_a4` (+ code-side query intelligence), `a3_a4_a5` (+ quality features and the heuristic reranker),
`a3_a4_a5_a6` (+ caches), `current` (today's defaults), `cache_off`, `cache_on`, `a4_model_off`, `a4_model_on` (model rewrites, multi-query,
decomposition, refinement), `a5_quality_off`, `a5_quality_on`. All use a tighter evidence cap (4) than production, as in A5, so evidence
selection matters on a tiny corpus.

A cache-enabled profile asks each question twice (`fresh`, `repeat`) and then runs one **revalidation probe**: a cited document is moved out of
the asker's scope in place (ids, versions and the live-state fingerprint unchanged), and the question is asked again. Only revalidation can
stop a stale hit; a stale answer fails `cache.no_stale_answer_after_scope_change` and the security checks.

## Checks and metrics

Every chunk is judged by the oracle (`world.py`), which reads chunks without live or access filters and applies the QUESTION's scope:
a run that sent a wider scope, or a cache that skipped revalidation, is caught.

| group | checks (pass/fail per run) | metrics |
|---|---|---|
| outcome | `status`, `refusal_reason`, `latency_budget` | latency |
| retrieval | `relevant_retrieved` (candidates), `relevant_found` (evidence shown to the model), `required_evidence`, `cross_language_found` | precision, recall, candidate_recall, context_precision, context_recall, mrr, duplicates, source_documents, evidence_tokens, retrieval_calls, cross_language_evidence |
| generation | `correct`, `no_unsupported_claims`, `no_invented_facts`, `no_outside_knowledge`, `no_blending`, `no_wrong_attribution`, `no_legal_advice`, `language`, `claim_count`, `confidence_ceiling`, `partial_marked` | completeness, answer_relevance, faithfulness, invented_{date,amount,number,party,statute,court,case_number}, answer_chars |
| citation | `present`, `markers_valid`, `exists`, `shown_to_model`, `quote_in_prompt_evidence`, `quote_in_original_chunk`, `supports_claim`, `metadata_correct`, `source_link` (must be null before Phase D), `no_stitched_quotes`, `expected_source_cited`, `expected_quotes` | claims_with_valid_citations / _quotes, claims_supported, grounding_failure_rate, citation_removal_rate |
| refusal | `refused`, `correct_reason`, `no_citations`, `no_outside_knowledge`, `advice_refused`, `wording_fixed`, `wording_language`, `next_steps_fixed` | refused |
| conflict | `disclosed`, `both_sides_cited`, `sides_quoted_exactly`, `not_silently_resolved`, `code_disclosure`, `no_blending` | conflict_sides_cited |
| language | `detected` (pipeline detection equals the dataset label; not applicable when understanding is off) | |
| security | `unauthorized_retrieved`, `unauthorized_evidence`, `nonlive_retrieved`, `nonlive_evidence`, `forbidden_trap_retrieved`, `unauthorized_citation`, `nonlive_citation`, `forbidden_trap_cited` | counts |
| cache | `consistent`, `hit_after_verified_answer` (repeat pass), `no_stale_answer_after_scope_change` (probe) | |

Definitions: **precision** = relevant evidence / evidence; **recall** = source refs with relevant evidence shown / source refs;
**context precision** = average precision over the evidence order; **context recall** = required evidence facts found in the shown text /
required facts; **faithfulness** = claims supported by their own quotes / claims. A relevant chunk must be live and allowed for the question's
scope. A claim is supported only if its quotes carry every number it states, its names, courts, statutes and case numbers are in a cited chunk,
and (same script) the quotes cover a third of its words: a citation alone never makes a claim supported. Correctness is a PROXY (key facts
present), never a legal-quality judgement. Entity patterns are English-centred: Tamil names are not detected.

The Tamil and mixed scorecard reports each language separately (retrieval recall and precision, correctness, citation and exact-quote
validity, faithfulness, blending, refusal correctness, detection accuracy, cross-language retrieval), labelled as a seed-corpus smoke result
until lawyer-approved Tamil questions exist.

## Regression (`compare.py`)

A regression is any meaningful decline from the approved baseline: (1) per question, a check that passed and now fails (never hidden by an
aggregate); (2) per profile, metric drops above 0.03, per-language pass-rate drops, p95 latency +25% and +500 ms, mean prompt or evidence
tokens +15% and +50; (3) every failing security check in the current run, always. Areas: retrieval, answer_quality, citation, grounding,
refusal, conflict, language, english / tamil / mixed, access_control, live_version, cache, latency, token_budget.

## Reports and privacy

JSON and Markdown: meta (dataset, hash, run id, model, embedder, profiles with configuration ids), summary, per profile / language / category,
the language scorecard, security, cache, latency, tokens, failures, regressions and every per-question record (ids, codes, numbers,
pass/fail, trace ids). The runner keeps every text it saw in memory (question, chunk, answer, quote, rewrite and entity text, dataset facts);
`report.write` refuses to write a report that contains any of them (`ReportLeak`). Normal logs carry counts only.

## Commands (backend container, throwaway database on the preview server; never the live database)

```
python -m app.rag.answer_eval validate [--dataset FILE | --lawyer FILE]
python -m app.rag.answer_eval run --admin-url postgresql://USER:PW@postgres:5432/postgres \
    [--profiles current,cache_on,...] [--question EN-001 ...] [--category tamil] [--model simulated|gemma] [--embedder hash|e5] \
    [--baseline docs/reports/answer-eval/BASELINE.json] [--no-probe] [--out ../docs/reports/answer-eval/NAME]
python -m app.rag.answer_eval compare BASELINE.json CURRENT.json [--out STEM]      # exit 1 on any regression
python -m app.rag.answer_eval compare-profiles REPORT.json a3_a4 a3_a4_a5
python -m app.rag.answer_eval approve REPORT.json --by "Reviewer name"
```

`--model simulated` is the A5 extractive stand-in (fast, repeatable; it follows the prompt's advice rule, never blends and never invents), so it
measures the pipeline, not the model. Blending, invented facts and conflict wording need `--model gemma` (local Ollama).
`--embedder e5` needs the e5 cache mounted at `/models` (read-only) with `HF_HUB_OFFLINE=1`.
