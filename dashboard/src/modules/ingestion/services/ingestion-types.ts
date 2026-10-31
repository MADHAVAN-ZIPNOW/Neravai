export type JobStatus =
  | 'DETECTED'
  | 'VALIDATING'
  | 'QUEUED'
  | 'EXTRACTING'
  | 'OCR_RUNNING'
  | 'OCR_REVIEW'
  | 'CLEANING'
  | 'LAYOUT_PROCESSING'
  | 'STRUCTURING'
  | 'CHUNKING'
  | 'EMBEDDING'
  | 'INDEXING'
  | 'ACCEPTANCE_TESTING'
  | 'COMPLETED'
  | 'COMPLETED_WITH_WARNINGS'
  | 'FAILED'
  | 'DEAD_LETTER'
  | 'SUPERSEDED'
  | 'ARCHIVED';

export type VersionStatus = 'ACTIVE' | 'PROCESSING' | 'SUPERSEDED' | 'ARCHIVED' | 'FAILED';

export interface Paged<T> {
  items: T[];
  total: number;
}

export interface DocumentRow {
  id: number;
  version_id: number | null;
  file_name: string;
  matter_name: string | null;
  file_type: string;
  version_number: number | null;
  version_status: VersionStatus | null;
  job_id: number | null;
  job_status: JobStatus | null;
  current_stage: string | null;
  page_count: number | null;
  chunk_count: number;
  embedding_count: number;
  created_at: string;
  completed_at: string | null;
}

export type RollbackStatus = 'NOT_NEEDED' | 'ROLLED_BACK' | 'ROLLBACK_FAILED';

export interface JobRow {
  id: number;
  document_version_id: number | null;
  file_name: string;
  status: JobStatus;
  current_stage: string | null;
  retry_count: number;
  error_message: string | null;
  rollback_status: RollbackStatus;
  warnings: string[];
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface JobEvent {
  stage: string;
  status: string;
  message: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface JobError {
  stage: string;
  page_number: number | null;
  error_type: string;
  message: string;
  retry_count: number;
  created_at: string;
}

export interface JobDetail extends JobRow {
  events: JobEvent[];
  errors: JobError[];
}

export interface DocumentVersionRow {
  id: number;
  version_number: number;
  version_status: VersionStatus;
  is_active: boolean;
  file_name: string;
  page_count: number | null;
  chunk_count: number;
  created_at: string;
  indexed_at: string | null;
  archived_at: string | null;
  alternate_of_version_id: number | null;
}

export interface DocumentDetail extends DocumentRow {
  versions: DocumentVersionRow[];
  latest_job: JobRow | null;
}

export type TableStatus = 'OK' | 'TABLE_NEEDS_REVIEW';

export interface PageRow {
  page_number: number;
  extraction_method: 'native_text' | 'ocr';
  ocr_confidence: number | null;
  /** ACCEPTED, REVIEW, NEEDS_REVIEW, OCR_FAILED, APPROVED or REJECTED */
  ocr_status: string | null;
  review_reason: string | null;
  table_status: TableStatus | null;
  ocr_dpi: number | null;
  layout_type: string | null;
  text_preview: string;
}

/** File-level metadata stored on every chunk row (plus the chunk's own fields, which ChunkRow already has). */
export interface ChunkMetadata {
  document_id: number;
  file_name: string;
  file_type: string;
  matter_name: string | null;
  folder_path: string;
  version_number: number;
  file_hash: string;
  page_count: number;
  ingested_at: string;
  chunk_index: number;
  start_page: number;
  end_page: number;
  section_title: string | null;
  paragraph_numbers: string[];
  token_count: number;
  content_hash: string;
}

export interface ChunkRow {
  id: number;
  document_id: number;
  document_version_id: number;
  chunk_index: number;
  start_page: number;
  end_page: number;
  section_title: string | null;
  paragraph_numbers: string[];
  token_count: number;
  content_hash: string;
  embedding_model: string;
  embedding_model_version: string;
  has_embedding: boolean;
  embedding_dims: number | null;
  created_at: string;
  metadata: ChunkMetadata;
  content: string;
}

export interface OverviewMetrics {
  documents_total: number;
  completed: number;
  processing: number;
  failed: number;
  needs_review: number;
  pages_total: number;
  chunks_total: number;
  vectors_total: number;
  queue_depth: number;
  dead_letter: number;
}

export interface QueueMetrics {
  queues: { name: string; messages_ready: number; messages_unacked: number }[];
  dead_letter: number;
  workers: { name: string; status: string; last_seen: string | null }[];
}

export interface OcrPage {
  document_id: number;
  file_name: string;
  page_number: number;
  ocr_confidence: number | null;
  ocr_status: string | null;
  review_reason: string | null;
  table_status: TableStatus | null;
}

export type ReviewAction = 'approve' | 'reject' | 'reocr';
export type ReocrDpi = 400 | 600;

export interface ReviewResult {
  ok: boolean;
  job_id: number;
}

export interface OcrMetrics {
  pages_ocr: number;
  avg_confidence: number | null;
  low_confidence: OcrPage[];
  failed: OcrPage[];
  needs_review: OcrPage[];
}

export interface DatabaseMetrics {
  chunks: number;
  vectors: number;
  index: { name: string; valid: boolean; size_bytes: number };
  embedding_model: string;
  embedding_model_version: string;
  db_size_bytes: number;
}

export interface ValidationFile {
  status: 'valid' | 'quarantine' | 'failed';
  file_type: string;
  detail: string | null;
}

export interface ValidationDuplicate {
  status: 'passed' | 'duplicate-of' | 'pending';
  duplicate_of: { document_id: number; file_name: string } | null;
  detail: string | null;
}

export interface ValidationPageMapping {
  expected: number;
  processed: number;
  missing: number[];
  status: 'ok' | 'mismatch';
}

export interface ValidationOcr {
  native_pages: number;
  ocr_pages: number;
  method: 'native_text' | 'ocr';
  avg_confidence: number | null;
  /** ACCEPTED, REVIEW, NEEDS_REVIEW, OCR_FAILED, APPROVED, REJECTED, PENDING (each optional). */
  status_counts: Record<string, number | undefined>;
  status: 'ok' | 'needs_review';
}

export interface ValidationTamil {
  status: 'passed' | 'needs_review';
  pages: { page_number: number; reason: string }[];
}

export interface ValidationSections {
  headings: number;
  annexures: number;
  sections: { kind: string; title: string; blocks: number }[];
}

export interface ValidationTables {
  tables: number;
  status: 'none' | 'ok' | 'needs_review';
  needs_review_pages: number[];
}

export interface ValidationChunks {
  chunks: number;
  min_tokens: number;
  max_tokens: number;
  avg_tokens: number;
  token_limit: number;
  over_limit: number;
  short: number;
  duplicates: number;
  embedded: number;
  status: 'ok' | 'problem';
}

export interface ValidationEmbeddings {
  expected: number;
  stored: number;
  status: 'ok' | 'mismatch';
}

export interface ValidationPgvector {
  inserted: number;
  index_valid: boolean;
  status: 'success' | 'failed' | 'no_chunks' | 'pending';
}

export interface ValidationAcceptance {
  status: 'passed' | 'warnings' | 'failed' | 'pending';
  tests: { name: string; passed: boolean; details: string | Record<string, unknown> | null }[];
}

export interface ValidationRollback {
  status: RollbackStatus;
  active_version_id: number | null;
  active_version_number: number | null;
  summary: string;
}

export interface ValidationResults {
  version_id: number | null;
  job_id: number | null;
  job_status: JobStatus | null;
  file_validation: ValidationFile;
  duplicate_check: ValidationDuplicate;
  page_mapping: ValidationPageMapping;
  ocr: ValidationOcr;
  tamil_sanity: ValidationTamil;
  section_detection: ValidationSections;
  table_validation: ValidationTables;
  chunk_validation: ValidationChunks;
  embedding_validation: ValidationEmbeddings;
  pgvector_insert: ValidationPgvector;
  acceptance: ValidationAcceptance;
  rollback: ValidationRollback;
}
