import { apiRequest } from '../../../lib/api-client';
import type { ModelList, RagAnswer } from '../types';

/**
 * Asks a question about the documents the signed-in user may see. The server searches, answers and checks every citation.
 * With a `conversationId` (the id of one of the user's own conversations) the server also saves the answer in that conversation's history.
 */
export function askDocuments(question: string, model: string | null, conversationId?: string | null): Promise<RagAnswer> {
  const body = { question, ...(model ? { options: { model } } : {}), ...(conversationId ? { conversation_id: String(conversationId) } : {}) };
  return apiRequest<RagAnswer>('/api/v1/rag/answers', { method: 'POST', body: JSON.stringify(body) });
}

/** The answer models the user may pick (only when Claude answers) and the server's default. */
export function listModels(): Promise<ModelList> {
  return apiRequest<ModelList>('/api/v1/rag/models');
}
