import { API_BASE_URL, ApiError, apiRequest, authHeaders } from '../../../lib/api-client';

export interface UploadRules {
  extensions: string[];
  types: { extension: string; label: string }[];
  max_bytes: number;
  max_mb: number;
  max_files_per_chat: number;
  messages: { type: string; size: string };
}

export type UploadStatus = 'waiting' | 'processing' | 'ready' | 'failed';

/** One document attached in a chat, as the server reports it. It is read as soon as it is attached, so it is 'ready' (or the upload is refused). */
export interface ChatDocument {
  id: number;
  file_name: string;
  file_type: string;
  size_bytes: number;
  created_at: string;
  status: UploadStatus;
  stage: string;
  progress: number;
  message: string | null;
  questions: number;
  last_asked_at: string | null;
}

export const chatDocumentsApi = {
  rules: () => apiRequest<UploadRules>('/api/chat-uploads/rules'),
  list: (chatId: string) => apiRequest<{ items: ChatDocument[] }>(`/api/chats/${chatId}/documents`),
  /** fetch cannot report upload progress, so the file goes through XMLHttpRequest. */
  upload: (chatId: string, file: File, onProgress: (percent: number) => void): Promise<void> =>
    new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open('POST', `${API_BASE_URL}/api/chats/${chatId}/documents`);
      Object.entries(authHeaders()).forEach(([key, value]) => request.setRequestHeader(key, value));
      request.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
      };
      request.onerror = () => reject(new ApiError(0, 'Cannot reach the API. Is the backend running?'));
      request.onload = () => {
        if (request.status >= 200 && request.status < 300) return resolve();
        let detail = `Upload failed (${request.status})`;
        try {
          const body = JSON.parse(request.responseText) as { detail?: unknown };
          if (typeof body.detail === 'string') detail = body.detail;
        } catch {
          /* not JSON */
        }
        reject(new ApiError(request.status, detail));
      };
      const body = new FormData();
      body.append('file', file);
      request.send(body);
    }),
};
