import { apiBlob, apiRequest, buildQuery } from '../../../lib/api-client';
import type {
  ArchiveBatch,
  ArchiveFilter,
  ArchiveFileList,
  ChunkRow,
  DatabaseMetrics,
  DocumentDetail,
  DocumentRow,
  FreshStartPreview,
  FreshStartResult,
  ImageList,
  ImageStatus,
  JobDetail,
  JobRow,
  OcrMetrics,
  OverviewMetrics,
  PageRow,
  PageText,
  Paged,
  PipelineBacklog,
  QualityScorecard,
  QueueMetrics,
  RetrievalCheck,
  ReocrDpi,
  ReviewAction,
  ReviewResult,
  RunResult,
  ValidationResults,
  VectorInfo,
} from './ingestion-types';

interface ListParams {
  status?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

function postImages(path: string, body: { paths?: string[]; all?: boolean }) {
  return apiRequest<{ done: number; missing: number }>(path, { method: 'POST', body: JSON.stringify(body) });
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
  documentViewer: (id: number) => apiBlob(`/api/documents/${id}/viewer`),
  documentPageText: (id: number, page: number) => apiRequest<PageText>(`/api/documents/${id}/pages/${page}/text`),
  documentValidation: (id: number) => apiRequest<ValidationResults>(`/api/documents/${id}/validation`),
  documentJobs: (id: number) => apiRequest<Paged<JobRow>>(`/api/documents/${id}/jobs`),

  jobs: (params: ListParams) => apiRequest<Paged<JobRow>>(`/api/jobs${buildQuery({ ...params })}`),
  job: (id: number) => apiRequest<JobDetail>(`/api/jobs/${id}`),

  retryJob: (id: number) => apiRequest<{ ok: boolean }>(`/api/jobs/${id}/retry`, { method: 'POST' }),
  reprocessDocument: (id: number) => apiRequest<{ ok: boolean }>(`/api/documents/${id}/reprocess`, { method: 'POST' }),
  deleteDocument: (id: number) => apiRequest<{ ok: boolean }>(`/api/documents/${id}`, { method: 'DELETE' }),

  chunkVector: (documentId: number, chunkId: number) =>
    apiRequest<VectorInfo>(`/api/documents/${documentId}/chunks/${chunkId}/vector`),

  images: (params: { status: ImageStatus; limit: number; offset: number }) =>
    apiRequest<ImageList>(`/api/images${buildQuery({ ...params })}`),
  imageThumbnail: (path: string, status: ImageStatus) => apiBlob(`/api/images/thumbnail${buildQuery({ path, status })}`),
  imageFile: (path: string, status: ImageStatus) => apiBlob(`/api/images/file${buildQuery({ path, status })}`),
  imagesOk: (paths: string[]) => postImages('/api/images/ok', { paths }),
  imagesOkAll: () => postImages('/api/images/ok', { all: true }),
  imagesNotOk: (paths: string[]) => postImages('/api/images/not-ok', { paths }),
  imagesPutBack: (paths: string[]) => postImages('/api/images/put-back', { paths }),

  backlog: () => apiRequest<PipelineBacklog>('/api/pipeline/backlog'),
  runPipeline: (batchSize: number) =>
    apiRequest<RunResult>('/api/pipeline/run', { method: 'POST', body: JSON.stringify({ batch_size: batchSize }) }),
  scorecard: () => apiRequest<QualityScorecard>('/api/quality/scorecard'),
  retrievalCheck: () => apiRequest<RetrievalCheck>('/api/quality/retrieval-check'),
  archiveBatches: () => apiRequest<{ batches: ArchiveBatch[] }>('/api/archive'),
  archiveFiles: (filter: ArchiveFilter) =>
    apiRequest<ArchiveFileList>(
      `/api/archive/files${buildQuery({ batch: filter.batch, folder: filter.folder, only_missing: filter.only_missing ? 'true' : '', limit: 500 })}`,
    ),
  archiveRestore: (filter: ArchiveFilter, paths: string[], all: boolean) =>
    apiRequest<{ restored: number; missing: number }>('/api/archive/restore', {
      method: 'POST',
      body: JSON.stringify({ batch: filter.batch, paths, all, folder: filter.folder, only_missing: filter.only_missing }),
    }),
  freshStartPreview: () => apiRequest<FreshStartPreview>('/api/pipeline/fresh-start/preview'),
  startFresh: (confirm: string) =>
    apiRequest<FreshStartResult>('/api/pipeline/fresh-start', { method: 'POST', body: JSON.stringify({ confirm }) }),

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
