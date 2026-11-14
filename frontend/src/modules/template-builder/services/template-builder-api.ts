import { apiRequest, buildQuery } from '../../../lib/api-client';
import type { ApproveResult, BuildChanges, BuildDetail, BuildList, BuildSummary, SaveResult, SaveStatus } from '../types';

const post = (body?: unknown): RequestInit => ({ method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });

export const templateBuilderApi = {
  upload: (file: File) => {
    const body = new FormData();
    body.append('file', file);
    return apiRequest<BuildSummary>('/api/template-builds', { method: 'POST', body });
  },
  list: (limit: number, offset: number) => apiRequest<BuildList>(`/api/template-builds${buildQuery({ limit, offset })}`),
  get: (id: number) => apiRequest<BuildDetail>(`/api/template-builds/${id}`),
  update: (id: number, changes: BuildChanges) =>
    apiRequest<BuildSummary>(`/api/template-builds/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  save: (id: number, status: SaveStatus) => apiRequest<SaveResult>(`/api/template-builds/${id}/save`, post({ status })),
  retry: (id: number) => apiRequest<BuildSummary>(`/api/template-builds/${id}/retry`, post()),
  discard: async (id: number): Promise<void> => {
    await apiRequest<unknown>(`/api/template-builds/${id}`, { method: 'DELETE' });
  },
  publish: (id: number) => apiRequest<SaveResult>(`/api/template-builds/${id}/publish`, post()),
  approve: (templateId: number, note?: string) =>
    apiRequest<ApproveResult>(`/api/templates/${templateId}/approve`, post({ note })),
};
