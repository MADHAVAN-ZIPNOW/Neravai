export type BuildStatus = 'queued' | 'running' | 'ready_for_review' | 'failed' | 'saved' | 'discarded';
export type Recommendation = 'ready_for_review' | 'blocked';
export type Decision = 'new_template' | 'new_version' | 'new_variant';

export interface BuildSummary {
  id: number;
  source_name: string;
  status: BuildStatus;
  stage: string | null;
  progress: number;
  created_by: string;
  created_at: string;
  finished_at: string | null;
  error_message: string | null;
  confidence: number | null;
  recommendation: Recommendation | null;
  petition_type: string | null;
  decision: string | null;
  template_id: number | null;
  batch_id: number | null;
}

export interface BuildList {
  items: BuildSummary[];
  total: number;
}

export interface RemovedFact {
  fact_type: string;
  variable: string | null;
  page: number | null;
  section: string | null;
  confidence: number;
  needs_confirmation: boolean;
  removed_only: boolean;
  preview: string;
}

export interface BuildFlag {
  severity: 'info' | 'warning' | 'blocker';
  code: string;
  message: string;
  section: string | null;
}

export interface BuildCheck {
  name: string;
  status: 'pass' | 'warn' | 'fail';
  details: string;
}

export interface MatchChange {
  section: string;
  change: 'added' | 'removed' | 'changed';
}

export interface BuildMatch {
  decision: 'duplicate' | Decision;
  similarity: number;
  reason: string;
  base_template_id: number | null;
  base_template_name: string | null;
  base_version: string | null;
  changes: MatchChange[];
}

/** The kinds of ground the petition relied on (labels and counts only, never the client's words). */
export interface BuildGrounds {
  types: { ground: string; mentions: number }[];
  dated_events: number;
}

export interface BuildReport {
  identity: {
    petition_type: string | null;
    petition_type_confidence: number;
    jurisdiction: string | null;
    language: string | null;
    notes: string[];
  };
  extraction: { method: string; pages: number; paragraphs: number; warnings: string[] };
  stats: {
    sections: number;
    variables: number;
    facts_removed: number;
    model: { asked?: number; failed?: number; model_unavailable?: boolean };
  };
  removed_facts: RemovedFact[];
  flags: BuildFlag[];
  checks: BuildCheck[];
  confidence: number;
  recommendation: Recommendation;
  match: BuildMatch;
  separate_filings: string[];
  grounds?: BuildGrounds;
}

export interface BuildSection {
  section_id: string;
  section_name: string;
  section_type: string;
  text: string;
  variables: string[];
  /** True when a lawyer changed this section's text after the build. */
  edited: boolean;
}

export interface BuildField {
  field_key: string;
  field_label: string;
  field_type: string;
  is_required: boolean;
  sensitive: boolean;
}

export interface BuildEvent {
  stage: string;
  status: string;
  detail: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface BuildDetail extends BuildSummary {
  report: BuildReport;
  sections: BuildSection[];
  fields: BuildField[];
  events: BuildEvent[];
  decisions: Record<string, unknown>;
  final_name: string | null;
  final_version: string | null;
}

export interface BuildChanges {
  decision?: Decision;
  base_template_id?: number;
  variant_label?: string;
  variant_description?: string;
  petition_type?: string;
  jurisdiction?: string;
  language?: 'Tamil' | 'English';
}

export type SaveStatus = 'draft' | 'ready_for_legal_review';

export interface SaveResult {
  template_id: number;
  template_name: string;
  version: string;
  status: string;
  file_path: string | null;
  action: string;
  counts: Record<string, number>;
}

export interface ApproveResult {
  template_id: number;
  version: string;
  status: string;
}

/** What the server accepts for an upload; the single source of truth for the limits shown and checked in the UI. */
export interface UploadFormat {
  kind: string;
  label: string;
  extensions: string[];
}

export interface BatchLimits {
  max_file_mb: number;
  max_files_per_batch: number;
  files_per_request: number;
  /** One ZIP of many petitions (any accepted format inside): its size limit and how many files it may hold. */
  max_zip_mb: number;
  max_zip_members: number;
  formats: UploadFormat[];
}

export interface BatchAccepted {
  build: BuildSummary;
  notes: string[];
}

export interface BatchDuplicate {
  file_name: string;
  existing_build_id: number;
  reason: string;
}

export interface BatchRejected {
  file_name: string;
  reason: string;
}

export interface BatchResponse {
  batch_id: number;
  accepted: BatchAccepted[];
  duplicates: BatchDuplicate[];
  rejected: BatchRejected[];
}

/** The answer to sending a ZIP: the server unpacks it in the background, in a batch of its own that it closes by itself. */
export interface ZipResponse {
  batch_id: number;
  unpack_status: UnpackStatus;
}

export type UnpackStatus = 'none' | 'queued' | 'running' | 'done' | 'failed';

/** What was found inside a ZIP. The two lists are capped by the server; the *_total numbers are the full counts. */
export interface UnpackInfo {
  found: number;
  accepted: number;
  duplicates_total: number;
  rejected_total: number;
  duplicates: BatchDuplicate[];
  rejected: BatchRejected[];
}

export type RefineStatus = 'waiting' | 'running' | 'done' | 'not_needed';

export interface RefinedGroup {
  petition_type: string;
  language: string;
  builds: number;
  common_sentences: number;
}

export interface BatchStatus {
  batch_id: number;
  created_at: string;
  total: number;
  queued: number;
  running: number;
  ready: number;
  failed: number;
  saved: number;
  discarded: number;
  /** True once the last file was sent (last=true); the comparison starts only after that and after every build finished. */
  closed: boolean;
  unpack_status: UnpackStatus;
  unpack_error: string | null;
  unpack: UnpackInfo | null;
  refine_status: RefineStatus;
  refined_groups: RefinedGroup[];
}
