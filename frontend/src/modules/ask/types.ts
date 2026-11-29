/** The response of POST /api/v1/rag/answers (docs/api-contract.md, "RAG answers"). Only the fields the screen uses. */
export interface RagCitation {
  marker: number;
  chunk_id: number;
  document_id: number;
  version: number | null;
  page_start: number;
  page_end: number;
  section: string | null;
  quotes: string[];
  /** How the chunk was found: dense / bm25 (document search, RAG) and/or kg (the knowledge graph). Missing in older answers. */
  found_by?: string[];
}

export interface ModelChoice {
  id: string | null;
  label: string;
  note: string;
}

export interface ModelList {
  provider: string;
  default: string | null;
  models: ModelChoice[];
}

/** One question and its outcome in the current conversation (kept in the browser only, never stored). */
export interface Exchange {
  question: string;
  answer: RagAnswer | null;
  error: string | null;
}

export type RagStatus = 'answered' | 'conflicting' | 'insufficient' | 'needs_clarification' | 'unavailable' | 'evidence_ready' | 'no_matching_version';

export interface RagAnswer {
  answer: string | null;
  opinion?: boolean;
  status: RagStatus;
  confidence: 'high' | 'medium' | 'low' | 'insufficient' | null;
  partial: boolean;
  citations: RagCitation[];
  refusal: { reason: string; next_steps: string[] } | null;
  model: { model: string } | null;
  trace_id: string;
  /** Up to four suggested next questions, written by Claude in the same reply as the answer. Missing in older answers. */
  follow_up_questions?: string[];
  /** True when the server returned this answer from its cache: the answer card shows it in light red. */
  from_cache?: boolean;
}
