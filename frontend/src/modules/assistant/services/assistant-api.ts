import { apiBlob, apiRequest, buildQuery } from '../../../lib/api-client';
import type {
  CaseChanges,
  CaseView,
  ExportChatRequest,
  ChatDetail,
  ChatSummary,
  GenerateResponse,
  ModelStatus,
  SendMessageResponse,
  GeneratedPetitionList,
  TemplateCatalog,
} from '../types';

const json = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) });

/** Saves a blob through a temporary link; the file is fetched with the login header, never from a public URL. */
export function saveBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const assistantApi = {
  templateCatalog: (filter: { petition_type?: string; jurisdiction?: string; language?: string } = {}) =>
    apiRequest<TemplateCatalog>(`/api/templates/catalog${buildQuery({ ...filter })}`),
  generatedPetitions: () => apiRequest<GeneratedPetitionList>('/api/generated-documents?limit=100&offset=0'),
  modelStatus: () => apiRequest<ModelStatus>('/api/ai/status'),
  listChats: () => apiRequest<ChatSummary[]>('/api/chats'),
  createChat: () => apiRequest<ChatSummary>('/api/chats', json({})),
  getChat: (chatId: number) => apiRequest<ChatDetail>(`/api/chats/${chatId}`),
  sendMessage: (chatId: number, content: string, model?: string) =>
    apiRequest<SendMessageResponse>(`/api/chats/${chatId}/messages`, json(model ? { content, model } : { content })),
  attachmentText: (chatId: number, file: File) => {
    const body = new FormData();
    body.append('file', file);
    return apiRequest<{ text: string; was_cut: boolean }>(`/api/chats/${chatId}/attachment-text`, { method: 'POST', body });
  },
  clearChat: (chatId: number) => apiRequest<{ status: string }>(`/api/chats/${chatId}/messages`, { method: 'DELETE' }),
  editCase: (caseId: number, changes: CaseChanges) =>
    apiRequest<CaseView>(`/api/cases/${caseId}`, { method: 'PATCH', body: JSON.stringify({ changes }) }),
  selectTemplate: (caseId: number, templateId: number) =>
    apiRequest<CaseView>(`/api/cases/${caseId}/select-template`, json({ template_id: templateId })),
  generate: (caseId: number) => apiRequest<GenerateResponse>(`/api/cases/${caseId}/generate`, json({})),
  /** The server writes the PDF / Word / CSV file for the chat; the browser sends the conversation because document answers are not stored. */
  exportChat: async (request: ExportChatRequest): Promise<void> => {
    const blob = await apiBlob('/api/exports/chat', json(request));
    saveBlob(blob, `lawyer-ai-chat-${new Date().toISOString().slice(0, 10)}.${request.format}`);
  },
  downloadDocument: async (documentId: number, format: 'docx' | 'pdf' = 'docx'): Promise<void> => {
    saveBlob(await apiBlob(`/api/generated-documents/${documentId}/download?format=${format}`), `petition_${documentId}.${format}`);
  },
};
