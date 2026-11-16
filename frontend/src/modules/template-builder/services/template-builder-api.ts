import { apiRequest, buildQuery } from '../../../lib/api-client';
import type {
  ApproveResult,
  BatchLimits,
  BatchResponse,
  BatchStatus,
  BuildChanges,
  BuildDetail,
  BuildList,
  BuildSummary,
  SaveResult,
  SaveStatus,
  ZipResponse,
} from '../types';

const post = (body?: unknown): RequestInit => ({ method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });

export const templateBuilderApi = {
  upload: (file: File) => {
    const body = new FormData();
    body.append('file', file);
    return apiRequest<BuildSummary>('/api/template-builds', { method: 'POST', body });
  },
  limits: () => apiRequest<BatchLimits>('/api/template-builds/limits'),
  /** One chunk of a batch (the server takes a few files per call). The first chunk has no batchId; later ones pass it.
   *  The chunk that holds the last file sends last=true, which closes the batch so the comparison can start. */
  uploadBatch: (files: File[], batchId: number | null, last: boolean) => {
    const body = new FormData();
    files.forEach((file) => body.append('files', file));
    const query = buildQuery({ batch_id: batchId ?? undefined, last: last ? 'true' : undefined });
    return apiRequest<BatchResponse>(`/api/template-builds/batch${query}`, { method: 'POST', body });
  },
  /** One ZIP of many petitions; the server unpacks it in the background into its own batch. */
  uploadZip: (file: File) => {
    const body = new FormData();
    body.append('file', file);
    return apiRequest<ZipResponse>('/api/template-builds/batch/zip', { method: 'POST', body });
  },
  batch: (id: number) => apiRequest<BatchStatus>(`/api/template-builds/batches/${id}`),
  list: (limit: number, offset: number) => apiRequest<BuildList>(`/api/template-builds${buildQuery({ limit, offset })}`),
  get: (id: number) => apiRequest<BuildDetail>(`/api/template-builds/${id}`),
  update: (id: number, changes: BuildChanges) =>
    apiRequest<BuildSummary>(`/api/template-builds/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  /** Replaces one section's text; the server refuses text with an unknown placeholder or a fact left in (422). */
  editSection: (id: number, sectionId: string, text: string) =>
    apiRequest<BuildDetail>(`/api/template-builds/${id}/sections/${encodeURIComponent(sectionId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ text }),
    }),
  /** Puts one section back to the text the builder produced. */
  revertSection: (id: number, sectionId: string) =>
    apiRequest<BuildDetail>(`/api/template-builds/${id}/sections/${encodeURIComponent(sectionId)}/edit`, { method: 'DELETE' }),
  save: (id: number, status: SaveStatus) => apiRequest<SaveResult>(`/api/template-builds/${id}/save`, post({ status })),
  retry: (id: number) => apiRequest<BuildSummary>(`/api/template-builds/${id}/retry`, post()),
  discard: async (id: number): Promise<void> => {
    await apiRequest<unknown>(`/api/template-builds/${id}`, { method: 'DELETE' });
  },
  publish: (id: number) => apiRequest<SaveResult>(`/api/template-builds/${id}/publish`, post()),
  approve: (templateId: number, note?: string) =>
    apiRequest<ApproveResult>(`/api/templates/${templateId}/approve`, post({ note })),
};
