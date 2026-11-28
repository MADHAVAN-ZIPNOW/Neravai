type MessageRole = 'user' | 'assistant' | 'system';

export interface ChatSummary {
  id: number;
  case_id: number;
  title: string;
  updated_at: string;
}

export interface ChatMessage {
  id: number;
  role: MessageRole;
  content: string;
  created_at: string;
}

export interface TemplateSummary {
  template_id: number;
  template_name: string;
  version: string;
  jurisdiction: string;
  language: string;
  file_path: string | null;
  variant_label?: string | null;
  variant_description?: string | null;
  older_versions?: TemplateVersionRef[];
}

export interface TemplateVersionRef {
  template_id: number;
  version: string;
}

export interface CatalogVersion {
  template_id: number;
  version: string;
  status: string;
  created_at: string;
  is_latest: boolean;
}

export interface CatalogVariant {
  variant_key: string;
  label: string;
  description: string | null;
  petition_type: string;
  jurisdiction: string;
  language: string;
  latest_template_id: number;
  versions: CatalogVersion[];
}

export interface TemplateCatalog {
  variants: CatalogVariant[];
}

/** One template field as the case panel shows it. `value` is whatever the field holds (text, number, rows...). */
export interface FieldView {
  key: string;
  label_en: string;
  label_ta: string;
  type: string;
  required: boolean;
  missing: boolean;
  value: unknown;
  options: string[];
  /** 'chat': the lawyer can give it by typing in the chat; 'form': it is filled in Edit case details. */
  group: 'chat' | 'form';
}

export interface CaseView {
  id: number;
  status: string;
  petition_type: string | null;
  jurisdiction: string | null;
  language: string | null;
  template: TemplateSummary | null;
  template_status: string | null;
  template_options: TemplateSummary[];
  fields: FieldView[];
  missing: string[];
  date_problems: string[];
  can_generate: boolean;
  latest_document_id: number | null;
}

export interface ChatDetail {
  chat: ChatSummary;
  messages: ChatMessage[];
  case: CaseView;
}

export interface SendMessageResponse {
  assistant_message: ChatMessage;
  case: CaseView;
}

export interface GenerateResponse {
  document_id: number;
  status: string;
  download_url: string;
  pending_sections: string[];
}

export interface ModelStatus {
  reachable: boolean;
  model: string;
  model_ready: boolean;
  message: string;
}

export interface ChildRow {
  name: string;
  date_of_birth: string;
  gender: string;
}

export interface DocumentRow {
  serial_number: number;
  document_date: string | null;
  document_name: string;
  document_type: string;
}

export type CaseChanges = Record<string, unknown>;

export interface Notice {
  kind: 'ok' | 'warn' | 'error';
  text: string;
}

export interface GeneratedPetition {
  document_id: number;
  case_id: number;
  chat_id: number | null;
  petition_type: string | null;
  template_name: string;
  variant_label: string | null;
  template_version: string;
  language: string | null;
  status: 'draft' | 'reviewed' | 'approved';
  petitioner_name: string | null;
  respondent_name: string | null;
  created_at: string;
}

export interface GeneratedPetitionList {
  items: GeneratedPetition[];
  total: number;
}

export type ExportFormat = 'pdf' | 'docx' | 'csv';

export interface ExportTurn {
  role: 'user' | 'assistant';
  text: string;
  at: string;
  source: 'docs' | 'web' | 'model' | null;
}

export interface ExportFilters {
  roles: Array<'user' | 'assistant'>;
  since?: string;
  until?: string;
  contains?: string;
  include_metadata: boolean;
}

export interface ExportChatRequest {
  format: ExportFormat;
  title: string;
  turns: ExportTurn[];
  filters: ExportFilters;
}
