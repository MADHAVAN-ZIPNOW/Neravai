# Retrieval evaluation (Phase 1)

Offline measurement of retrieval quality: dense, BM25, the metadata-filtered variants and the RRF fusion (ColBERT and multi-vector are included only
when switched on), scored against **lawyer-approved** golden questions. Code: `backend/app/rag/eval/`. Tables: migration `0011` (new tables only).
Run everything with `python -m app.rag.eval <command>` inside the backend container.

## The rules

- A question is ground truth only when a lawyer has approved it. The database refuses an approval without a reviewer and a review time.
  Questions that I draft are always `draft`; I never approve anything. Synthetic questions are never ground truth.
- Labels point at a **stable anchor** (document key, page range, evidence quote), never at a chunk id, because reprocessing recreates chunk ids.
  At run time each label is resolved to the chunk ids that are live now. A label that no longer resolves is listed as *stale* and left out of the scores;
  it is not counted as a miss.
- Reports contain question ids, numbers and chunk ids only: never a question, a chunk text or a document name. The Excel review file does contain
  client text (the evidence), so it stays on this PC.
- Fewer than 100 approved questions means every report says **Directional: insufficient sample size for release decisions**, shows the sample size and a
  bootstrap 95% interval for each number, and a regression is a warning, not a build failure.
  Gates: 15 approved questions before M3 ends, 30 before a reranker may be made default, 100 before any metric is a release gate.

## Workflow

1. `draft` builds candidate questions with proposed evidence from live chunks (case number, parties, court + date, distinctive words; English and Tamil).
   They are biased towards findable questions, so lawyers correct or reject them. Follow-up and clarification questions must be written by lawyers.
2. `export-review --out review.xlsx` writes an Excel file: sheet *Questions* (decision, reviewer, comment columns) and sheet *Evidence* (document, pages, quote).
3. The lawyer sets `decision` to `approved`, `rejected` or `needs_change`, fills `reviewer`, may edit the question and the evidence rows (delete, add, change pages or quote).
4. `import-review review.xlsx` validates every row and reports problems by row (without printing text). Only valid rows are saved, with reviewer, status, time and comment.
   Without `--partial` nothing is saved if any row has a problem. Only `approved` questions are evaluated.
5. `run --label baseline` evaluates the approved questions, stores the run and writes `report.json` and `report.md` to `EVAL_REPORT_DIR`.
6. `compare` compares the newest run with the previous one (or `--current` / `--previous`): paired, question by question, overall and per segment.
   Exit code 1 only when the gate is active (100+ questions) and something regressed.
7. `list` shows counts by status and language. `report` prints a stored run. `ci` is a self-test of the harness on a synthetic fixture (no database).

## What is measured

Per question and per method (dense, bm25, metadata_dense, metadata_bm25, rrf): recall@5/10/20, precision@5/10, MRR, nDCG@10 (graded: grade 2 counts three times grade 1),
hit rate@10, page coverage (share of the labelled pages touched by the top 10), entity coverage (required entities found in the top 10 text or metadata),
exact and near-duplicate rate in the top 10, latency. For the fusion: what each method supplies, what only it supplies, and the recall@10 lost when it is left out.
The metadata-filtered methods only run for questions that have `required_filters`. Searches run with an unrestricted scope, so access rules never hide labelled evidence.

Reports have a section for English, Tamil and mixed questions and for each tag: case-number lookup, date, party/judge, statute, metadata-filtered, duplicate-heavy
(a question's `tags`). The latency of a regression needs both a 25% rise in p95 and at least 25 ms (`EVAL_LATENCY_MIN_RISE_MS`), because tiny timings are noise.

## Settings

`EVAL_TOP_K` (20), `EVAL_BOOTSTRAP_SAMPLES` (1000), `EVAL_REGRESSION_DROP` (0.03), `EVAL_LATENCY_RISE` (0.25), `EVAL_LATENCY_MIN_RISE_MS` (25),
`EVAL_MIN_QUESTIONS_FOR_GATE` (100), `EVAL_REPORT_DIR` (`<DATA_ROOT>/eval/reports`).

## Tests

`tests/test_eval_metrics.py` (metrics checked against hand-worked numbers), `tests/test_eval_review.py` (golden rules, Excel round-trip, error messages without text),
`tests/test_eval_runner_report.py` (runner, report, comparison, self-test), `tests/test_eval_db.py` (constraints, store, stable labels including a reprocessed document,
drafting, the review round-trip, the runner on real tables; needs `SEARCH_TEST_ADMIN_URL`). A mutation check plants nine bugs in the metrics, comparison, review gate and
label resolution; the tests catch all nine.
