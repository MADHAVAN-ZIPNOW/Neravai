import { API_BASE_URL, ApiError, apiRequest, authHeaders } from '../../../lib/api-client';

/** What the server tells the app while Claude works in the user's project folder (one JSON object per line). */
export type AgentEvent =
  | { type: 'start'; run: string }
  | { type: 'text'; text: string }
  | { type: 'progress'; text: string }
  | { type: 'tool_request'; id: string; tool: string; args: Record<string, unknown> }
  | { type: 'done'; reply: string }
  | { type: 'error'; message: string };

export interface AgentRequest {
  message: string;
  folder: string;
  history: { role: 'user' | 'assistant'; content: string }[];
  model: string;
}

function parseLine(line: string): AgentEvent | null {
  if (!line.trim()) return null;
  try {
    const value: unknown = JSON.parse(line);
    return typeof value === 'object' && value !== null && typeof (value as { type?: unknown }).type === 'string' ? (value as AgentEvent) : null;
  } catch {
    return null;
  }
}

/** Sends the message and calls `onEvent` for every event until the stream ends. A tool request is handled before the next event is read. */
export async function streamProjectAgent(request: AgentRequest, onEvent: (event: AgentEvent) => Promise<void> | void, signal: AbortSignal): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/chat/project-agent`, {
      method: 'POST', signal, body: JSON.stringify(request), headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    });
  } catch {
    if (signal.aborted) return;
    throw new ApiError(0, 'Cannot reach the API. Is the backend running?');
  }
  if (!response.ok || !response.body) {
    let detail = `Request failed (${response.status})`;
    try { const body = (await response.json()) as { detail?: unknown }; if (typeof body.detail === 'string') detail = body.detail; } catch { /* not JSON */ }
    throw new ApiError(response.status, detail);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newline = buffer.indexOf('\n');
      while (newline >= 0) {
        const event = parseLine(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        if (event) await onEvent(event);
        newline = buffer.indexOf('\n');
      }
    }
  } catch (error) {
    if (!signal.aborted) throw error;
  }
}

/** The outcome of one tool request (done, refused by the user, or failed), so Claude can carry on. */
export async function sendToolResult(run: string, id: string, ok: boolean, text: string): Promise<void> {
  await apiRequest(`/api/chat/project-agent/${encodeURIComponent(run)}/tool-result`, { method: 'POST', body: JSON.stringify({ id, ok, text }) });
}
