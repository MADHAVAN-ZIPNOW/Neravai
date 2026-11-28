import { apiRequest } from '../../../lib/api-client';
import type { ModelList, RagAnswer } from '../types';

/** Asks a question about the documents the signed-in user may see. The server searches, answers and checks every citation. */
export function askDocuments(question: string, model: string | null, chatId: number | null = null): Promise<RagAnswer> {
  // chatId: limit the answer to the documents uploaded in that chat (the server checks they are the caller's own).
  const options = { ...(model ? { model } : {}), ...(chatId !== null ? { chat_id: chatId } : {}) };
  const body = Object.keys(options).length > 0 ? { question, options } : { question };
  return apiRequest<RagAnswer>('/api/v1/rag/answers', { method: 'POST', body: JSON.stringify(body) });
}

/** The answer models the user may pick (only when Claude answers) and the server's default. */
export function listModels(): Promise<ModelList> {
  return apiRequest<ModelList>('/api/v1/rag/models');
}
