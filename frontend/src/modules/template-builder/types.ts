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
}

export interface BuildSection {
  section_id: string;
  section_name: string;
  section_type: string;
  text: string;
  variables: string[];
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
