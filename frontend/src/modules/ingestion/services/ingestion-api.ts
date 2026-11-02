import { apiRequest, buildQuery } from '../../../lib/api-client';
import type {
  ChunkRow,
  DatabaseMetrics,
  DocumentDetail,
  DocumentRow,
  JobDetail,
  JobRow,
  OcrMetrics,
  OverviewMetrics,
  PageRow,
  Paged,
  QueueMetrics,
  ReocrDpi,
  ReviewAction,
  ReviewResult,
  ValidationResults,
} from './ingestion-types';

interface ListParams {
  status?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export const ingestionApi = {
  stages: () => apiRequest<string[]>('/api/pipeline/stages'),
  overview: () => apiRequest<OverviewMetrics>('/api/metrics/overview'),
  queue: () => apiRequest<QueueMetrics>('/api/metrics/queue'),
  ocr: () => apiRequest<OcrMetrics>('/api/metrics/ocr'),
  database: () => apiRequest<DatabaseMetrics>('/api/metrics/database'),

  documents: (params: ListParams) => apiRequest<Paged<DocumentRow>>(`/api/documents${buildQuery({ ...params })}`),
  document: (id: number) => apiRequest<DocumentDetail>(`/api/documents/${id}`),
  documentPages: (id: number) => apiRequest<PageRow[]>(`/api/documents/${id}/pages`),
  documentChunks: (id: number, params: ListParams) =>
    apiRequest<Paged<ChunkRow>>(`/api/documents/${id}/chunks${buildQuery({ ...params })}`),
  documentValidation: (id: number) => apiRequest<ValidationResults>(`/api/documents/${id}/validation`),
  documentJobs: (id: number) => apiRequest<Paged<JobRow>>(`/api/documents/${id}/jobs`),

  jobs: (params: ListParams) => apiRequest<Paged<JobRow>>(`/api/jobs${buildQuery({ ...params })}`),
  job: (id: number) => apiRequest<JobDetail>(`/api/jobs/${id}`),

  retryJob: (id: number) => apiRequest<{ ok: boolean }>(`/api/jobs/${id}/retry`, { method: 'POST' }),
  reprocessDocument: (id: number) => apiRequest<{ ok: boolean }>(`/api/documents/${id}/reprocess`, { method: 'POST' }),
  deleteDocument: (id: number) => apiRequest<{ ok: boolean }>(`/api/documents/${id}`, { method: 'DELETE' }),

  me: () => apiRequest<{ username: string; role: string }>('/api/me'),

  reviewPage: (documentId: number, page: number, action: ReviewAction, dpi?: ReocrDpi) =>
    apiRequest<ReviewResult>(`/api/documents/${documentId}/pages/${page}/${action}`, {
      method: 'POST',
      body: action === 'reocr' ? JSON.stringify({ dpi }) : undefined,
    }),

  upload: (files: File[]) => {
    const body = new FormData();
    files.forEach((file) => body.append('files', file));
    return apiRequest<{ accepted: string[] }>('/api/upload', { method: 'POST', body });
  },
};
