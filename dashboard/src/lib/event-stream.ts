import { API_BASE_URL, authHeaders } from './api-client';

export type ConnectionStatus = 'connecting' | 'live' | 'offline';

export interface LiveEvent {
  type: 'job_event';
  job_id: number;
  file_name: string;
  stage: string;
  status: string;
  message: string | null;
  created_at: string;
}

interface StreamHandlers {
  onEvent: (event: LiveEvent) => void;
  onStatus: (status: ConnectionStatus) => void;
}

const MIN_RETRY_MS = 1000;
const MAX_RETRY_MS = 15000;

function isLiveEvent(value: unknown): value is LiveEvent {
  if (typeof value !== 'object' || value === null) return false;
  const record = value as Record<string, unknown>;
  return record.type === 'job_event' && typeof record.job_id === 'number';
}

function parseBlock(block: string): LiveEvent | null {
  const data = block
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trim())
    .join('');
  if (!data) return null;
  try {
    const parsed: unknown = JSON.parse(data);
    return isLiveEvent(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

async function readStream(signal: AbortSignal, handlers: StreamHandlers): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/events`, {
    headers: { ...authHeaders(), Accept: 'text/event-stream' },
    signal,
  });
  if (!response.ok || !response.body) throw new Error(`Event stream failed (${response.status})`);

  handlers.onStatus('live');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    let boundary = buffer.indexOf('\n\n');
    while (boundary !== -1) {
      const event = parseBlock(buffer.slice(0, boundary));
      if (event) handlers.onEvent(event);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf('\n\n');
    }
  }
}

/** Streams /api/events with an Authorization header (native EventSource cannot). Returns a stop function. */
export function startEventStream(handlers: StreamHandlers): () => void {
  const controller = new AbortController();
  let retryMs = MIN_RETRY_MS;

  async function loop(): Promise<void> {
    while (!controller.signal.aborted) {
      handlers.onStatus('connecting');
      try {
        await readStream(controller.signal, handlers);
        retryMs = MIN_RETRY_MS;
      } catch {
        if (controller.signal.aborted) return;
      }
      handlers.onStatus('offline');
      await new Promise((resolve) => setTimeout(resolve, retryMs));
      retryMs = Math.min(retryMs * 2, MAX_RETRY_MS);
    }
  }

  void loop();
  return () => controller.abort();
}
