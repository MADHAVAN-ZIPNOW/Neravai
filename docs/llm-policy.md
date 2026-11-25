# LLM policy: Claude only

**Decision (25 November 2026, owner's instruction):** Lawyer AI uses **Claude only** for every generated text. We will **never** use Ollama or Gemma.

## Rules

1. **Claude is the only model provider** for all generation: RAG answers, chat, petition builder, template creation, drafting, review, and knowledge-graph extraction.
2. **No Ollama, no Gemma, no Qwen, no other local or third-party model** for any of the above. This holds for the demo, for development and for production.
3. **No fallback to a local model.** If Claude is unavailable, the feature fails with a clear message (or, for RAG, returns a refusal or the code-built text). It does not silently switch to another model.
4. **Claude is reached through the existing subscription login** (`ClaudeCodeLlm`, `claude_agent_sdk`). The credential is `CLAUDE_CODE_OAUTH_TOKEN`, kept only in `.env`. It must never go in code, Docker Compose files, logs, screenshots or chat.
5. **Model names are configuration, not code.** Defaults: `claude-opus-5-5` for quality-critical work, `claude-sonnet-5-5` in the demo for speed. Change them with environment variables (`RAG_CLAUDE_MODEL`, `PETITION_CLAUDE_MODEL`), not by editing code.
6. **Web search is a Claude tool** (`WebSearch`, `WebFetch`). Web results are shown in their own labelled section and never mixed into citations to our own documents.

## What this does not cover

- **Embeddings** are not generation. The search index uses the open embedding model `intfloat/multilingual-e5-base`, which runs locally on CPU. This stays.
- **The knowledge graph** (Neo4j) stores links between legal entities. It is not a language model.

## Dead code removed (25 November 2026)

The Ollama and Gemma code from before this decision has been removed:

- **RAG:** `ollama_llm.py` is gone. The shared reply type, client protocol and error codes now live in `app/rag/generation/llm_types.py`. `RAG_LLM_PROVIDER` accepts only `claude` (default) and `claude_api`. The settings `llm_model`, `llm_base_url` and `llm_seed` are removed.
- **Token counting:** the Gemma tokenizer is replaced by the tokenizer of the cached e5 model (`RAG_TOKENIZER_PATH`, default `/models/hub/models--intfloat--multilingual-e5-base`). The count is approximate for Claude, so the evidence budget leaves room.
- **Petition code:** `ollama_client.py` became `petition_llm_client.py` (a base class with the extraction logic and no HTTP code). The only implementation is `ClaudePetitionClient`. `petition_llm()` always returns Claude. The `OLLAMA_*` settings are gone.
- **Config and tests:** the Ollama variables are removed from the compose files and `.env.example`, and the Ollama HTTP tests are replaced by tests of the shared extraction logic.

Historical plans and evaluation reports under `docs/` still mention Gemma. They record past work and were left as they are.

Set `RAG_LLM_PROVIDER=claude` everywhere. Do not install Gemma or run Ollama.
