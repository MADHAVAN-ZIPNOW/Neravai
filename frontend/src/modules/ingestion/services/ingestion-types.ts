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

/** Plain-language reason a job failed, and whether the Retry button can help (null while the job is not failed). */
export interface JobFailure {
  reason: string;
  retryable: boolean;
  advice: string;
}

export interface PipelineBacklog {
  source_available: boolean;
  source_total: number;
  remaining: number;
  unfinished_jobs: number;
  parked_jobs: number;
  parked_files: string[];
  /** Documents with unreadable or nothing-searchable text that the Run button will read again. */
  rerun_documents: number;
  batch_size: number;
  /** False when the job queue (Redis) does not answer: counts still show, running the pipeline must wait. */
  queue_available?: boolean;
}

export interface RetrievalScores {
  probes: number;
  hit_at_1: number | null;
  hit_at_5: number | null;
  mrr: number | null;
}

/** Result of the search check: how often a question built from stored text finds the chunk it came from. */
export interface RetrievalCheck extends RetrievalScores {
  note?: string;
  top_k?: number;
  by_group?: Record<string, RetrievalScores>;
  misses?: { query: string; kind: string; expected: string }[];
}

export interface ScoreCriterion {
  name: string;
  label: string;
  /** 0 to 1, or null when there is nothing to measure yet. */
  value: number | null;
  weight: number;
  detail: string;
}

export interface QualityScorecard {
  /** 0 to 100, or null when nothing is stored yet. */
  score: number | null;
  grade: string;
  criteria: ScoreCriterion[];
  not_measured: string[];
  chunks: number;
  unreadable_chunks: number;
  documents_with_problems: { document_id: number; file_name: string; ok: number; suspect: number; garbled: number }[];
}

/** One Start-fresh archive: the time it ran and how many files it set aside, per folder they came from. */
export interface ArchiveBatch {
  name: string;
  files: number;
  by_folder: Record<string, number>;
}

export interface ArchiveFile {
  /** 'folder/relative/path' inside the archive batch. */
  path: string;
  name: string;
  folder: string;
  size_bytes: number;
  /** True when a later Run would load this file again from the source folder anyway. */
  in_source: boolean;
}

export interface ArchiveFileList {
  items: ArchiveFile[];
  total: number;
}

export interface ArchiveFilter {
  batch: string;
  folder: string;
  only_missing: boolean;
}

/** What Start fresh would remove and move. `blocked_reason` says why it cannot run right now (null when it can). */
export interface FreshStartPreview {
  documents: number;
  pages: number;
  chunks: number;
  vectors: number;
  jobs: number;
  files: Record<string, number>;
  archive_folder: string;
  blocked_reason: string | null;
}

export interface FreshStartResult {
  removed: { documents: number; pages: number; chunks: number; vectors: number; jobs: number };
  archived_files: Record<string, number>;
  archive_folder: string;
  queue_messages_purged: number;
}

export interface RunResult {
  resumed: number;
  rerun: number;
  copied: number;
  failed: number;
  remaining: number | null;
  /** Why files were not loaded (for example: the pipeline is still busy), or null. */
  note: string | null;
}

export interface VectorNeighbour {
  chunk_id: number;
  chunk_index: number;
  document_id: number;
  file_name: string;
  similarity: number;
  preview: string;
}

export interface VectorInfo {
  chunk_id: number;
  dims: number;
  norm: number;
  min: number;
  max: number;
  mean: number;
  values: number[];
  neighbours: VectorNeighbour[];
}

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
  failure: JobFailure | null;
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

export interface PageText {
  page_number: number;
  text: string;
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
  /** Case-level facts read from the document (best effort, so every one can be empty). Older chunks lack them. */
  document_type?: string | null;
  petition_title?: string | null;
  petition_title_source?: 'heading' | 'file_name' | null;
  case_numbers?: string[];
  case_number?: string | null;
  case_year?: number | null;
  court?: string | null;
  petitioner?: string | null;
  respondent?: string | null;
  document_date?: string | null;
  client_folder?: string | null;
  case_folder?: string | null;
  /** From the chunk's own text. */
  language?: 'tamil' | 'english' | 'mixed';
  has_table?: boolean;
  id_number_flags?: string[];
}

/** waiting = held until someone decides; rejected = decided "Not OK" and set aside (kept, not deleted). */
export type ImageStatus = 'waiting' | 'rejected';

export interface ImageItem {
  path: string;
  name: string;
  size_bytes: number;
  modified: number;
}

export interface ImageList {
  items: ImageItem[];
  total: number;
  /** Where these files are on the machine, so unwanted ones can be deleted by hand. */
  folder: string;
  waiting: number;
  rejected: number;
}

export interface TextQuality {
  score: number;
  /** ok = readable, suspect = readable but doubtful, garbled = unreadable (never indexed). */
  verdict: 'ok' | 'suspect' | 'garbled';
  reasons: string[];
  tamil_tokens: number;
  latin_tokens: number;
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
  text_quality: TextQuality;
}

export interface OverviewMetrics {
  pages_total: number;
  chunks_total: number;
  vectors_total: number;
  queue_depth: number;
  dead_letter: number;
  /** Every received file is in exactly one of the five boxes below, so they add up to files_received. */
  files_received: number;
  in_vector_db: number;
  partly_in_vector_db: number;
  needs_review: number;
  in_progress: number;
  failed_or_skipped: number;
  pages_held: number;
  chunks_without_vector: number;
  /** Chunks in the vector DB whose text is unreadable. Should be 0. */
  unreadable_chunks: number;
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
