# RAG answer path (Phase A3)

`POST /api/v1/rag/answers` answers a question from the user's own documents with Gemma 3 4B-it (Q4_K_M) running in the local Ollama.
Every sentence of the answer is a **claim the code has verified**; otherwise the endpoint refuses. Nothing leaves this machine.
Thresholds and the confidence rules are UNTUNED until 15 lawyer-approved golden questions exist.

## Pipeline

`plan -> retrieve -> fusion -> diversity -> context -> generate -> verify` (`app/rag/service.py`, stages run by `StageRunner`).

| Stage | Code | What it does |
|---|---|---|
| plan, retrieve | `retrieval/planner.py`, `orchestrator.py` | A2: four concurrent searches, ACL and live-version filters in SQL |
| fusion | `retrieval/fusion_stage.py` | existing `ResultFusionService` (RRF, dedupe); re-checks live version and AccessScope |
| diversity | `retrieval/diversity.py` | per-document cap after fusion |
| context | `context/builder.py`, `tokens.py` | evidence cap, then the token budget measured with the real Gemma tokenizer |
| generate | `generation/stage.py`, `ollama_llm.py`, `schema.py` | versioned prompt, Ollama structured output (JSON schema) |
| verify | `verification/*` | refusal handling, citation validation, grounding, answer composition |

Any refusal ends the pipeline (`stop_reason`); later stages are traced as `not_run`.

## Prompt templates (outside the business logic)

`app/rag/prompts/<name>/<version>/{manifest.json, system.txt, user.txt}`; the version is `RAG_PROMPT_VERSION` (default `v1`).
The loader (`prompting/registry.py`) checks the folder against the manifest and each file's `{{placeholders}}` against the list, and computes a
content hash that is stored with every answer (`model.prompt_version`, trace). To change wording: copy `v1` to `v2`, edit, set the variable;
`v1` stays reproducible. `tests/test_rag_prompting.py` pins the required rules (grounding, citations, no outside knowledge, no invented
identifiers, refusal, conflict disclosure, injection defence, Tamil, JSON, confidence), so an edit cannot silently drop one.

**Separation.** The system message holds the rules only. The user message holds the question between `<<<QUESTION id>>>` markers and the
sources between `<<<EVIDENCE id>>>` markers; each source sits in an `=== SOURCE Sn ===` frame. `id` is derived from the trace id, and text
from documents and the question is neutralised (`<<<`, `>>>` and lines starting with `===` are altered), so it cannot close or imitate a
section. Placeholders are filled in one pass, so a document containing `{{x}}` is never expanded. Legal advice is forbidden unless
`RAG_ALLOW_LEGAL_ADVICE=true`.

## Structured output and verification

Ollama receives a JSON schema (`format`): `status`, `refusal_reason`, `claims[{text, citations[{source_id, quote}]}]`, `conflicting_source_ids`,
`confidence`. `source_id` is an enum of the ids really in the prompt. The model's reply is then **never trusted**:

1. **Refusal handling** - a model refusal maps to a fixed status and message (never model text).
2. **Citation validation** - each citation must name a source in this request; its chunk is re-checked in the database for the user's
   AccessScope, live embedding tag and ACTIVE version (`PostgresChunkVisibility`). Invalid citations are removed; a claim with none is dropped.
3. **Grounding** - each quote must be an exact excerpt of *its own* source (spacing, case, quote style aside; `...` may skip text); every
   number of two or more digits in the claim must appear in its supporting sources; repeated statements are kept once.
4. **No claim left -> refusal** (`no_valid_citation` or `not_grounded`).
5. **Composition** - the answer text is built from the surviving claims only, each followed by `[n]`; confidence is the lower of the model's
   value and a cap from the checks (one document, dropped claims, degraded search, truncated source, partial or conflicting evidence), never
   above `RAG_MAX_CONFIDENCE` (default `medium`: `high` stays unused until an entailment check exists).

## Token budget

`budget = min(RAG_EVIDENCE_TOKEN_BUDGET, RAG_LLM_NUM_CTX - RAG_LLM_MAX_OUTPUT_TOKENS - fixed prompt)`, where the fixed prompt (rules + question + markers +
chat template) is measured. Defaults: window 4,096, answer reserve 640, rules about 985 tokens, so about 2,350 tokens for sources (5 Tamil
chunks of about 400 tokens, or 6 English chunks of about 310). Sources are taken in rank order; one that does not fit is skipped whole; only
when the best source alone is too long is it cut (marked `[... cut ...]`, `truncated`). The prompt is checked against the window again before
the call. The numbers are in the trace and metrics (`evidence_tokens`, `budget_tokens`, `dropped_for_budget`, `prompt_tokens`, `output_tokens`).

## API

Off by default (`RAG_ENDPOINT_ENABLED`): 404 even before login. On: login required, audit line `rag.audit` (user, role, trace, filter names, status,
confidence, citation count, latency; never question or answer). Request: `question`, optional `filters`, `conversation_id`, `history` (accepted,
not used yet), `options.as_of` (refused with 422: not supported yet). Response: `answer`, `status` (`answered`, `conflicting`, `insufficient`,
`needs_clarification`, `unavailable`), `confidence`, `partial`, `citations[{marker, chunk_id, document_id, version, page_start, page_end, section,
quotes, source_url:null}]`, `retrieval`, `verdict`, `refusal`, `grounding` (counts), `model` (name, prompt version, token counts), `trace_id`.
`GET /api/v1/rag/metrics` (admin): counts by status, refusal code and confidence, tokens, claims, p50/p95 latency per stage. No text anywhere.

### Follow-up questions in a saved chat (conversation context)

With `conversation_id` (one of the caller's own chats), a short follow-up such as "and the second accused?" is first rewritten into a standalone
question from the earlier turns **saved on the server** (ownership and document access are rechecked; an answer whose source is no longer open
to the user contributes only its question; `history` sent by the client is still ignored). The standalone question goes through the normal pipeline
and the answer cache (the cache key is the standalone question alone, so the same follow-up asked again, or the same question typed in full, is a
cache hit and never calls the answer model). Answer History saves the question as typed. A first question, a specific question, a chat with no saved
turns, a failed or unsafe rewrite, or `CHAT_CONVERSATION_CONTEXT=false` leaves the request exactly as before.

**Latency:** the rewrite is one extra, tool-free Claude call (low effort, 25 s limit) made before the cache lookup, only for a follow-up in a saved
chat, so a cache hit on a follow-up still costs that one call (typically a few seconds) but not the answer generation. Two runs of the rewrite can
word the question differently, which is a cache miss for the second one; nothing else is cached for it (no separate rewrite cache).

## Settings (`RAG_*`)

`LLM_MODEL`, `LLM_BASE_URL` (else `OLLAMA_BASE_URL`), `LLM_NUM_CTX`, `LLM_MAX_OUTPUT_TOKENS`, `LLM_TIMEOUT_S`, `LLM_SEED`, `LLM_MAX_CONCURRENT`,
`LLM_QUEUE_TIMEOUT_S`, `PROMPT_VERSION`, `TOKENIZER_PATH`, `ALLOW_LEGAL_ADVICE`, `ANSWER_MAX_CLAIMS`, `MIN_QUOTE_CHARS`, `MAX_CONFIDENCE`; plus the A1/A2 ones.
Invalid values stop start-up.

## Deployment checklist (not done by this change)

- Mount the Gemma tokenizer files (`tokenizer.json`) into the api container and point `RAG_TOKENIZER_PATH` at them. Without them every answer is a
  refusal `unavailable` (no estimate is used). Dev copy: `E:\MADHAVAN\DTEK\Devloper\models\gemma3-tokenizer`.
- `OLLAMA_BASE_URL` already reaches the host Ollama; the model must be pulled (`gemma3:4b-it-q4_K_M`). First call after idle loads the model (~40-70 s).
- `tokenizers==0.22.2` is now listed in `requirements.txt` (it was already installed through `transformers`).

## Known limits (by design in A3)

- No entailment check: a claim can cite real quotes yet combine them wrongly (seen once with Gemma on Tamil). That is why `high` confidence is off.
- No contradiction detection: conflict disclosure depends on the model (it flagged a conflict in one run and missed it in another).
- Names, courts and statutes are protected by the exact-quote rule and the prompt, not by an entity check; numbers are checked in code.
- Answers are slow on this machine (about 8 tokens a second): 5-15 s for short answers, up to about a minute for long Tamil ones.
- Conversation history, query rewriting, reranking, `as_of`, streaming and PII redaction are not part of A3.
- The Tamil refusal and conflict wording is provisional until a Tamil-speaking lawyer approves it.
