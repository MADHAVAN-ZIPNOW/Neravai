import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { assistantApi } from '../services/assistant-api';
import type { ModelStatus } from '../types';

export type ModelState = 'checking' | 'ready' | 'model-missing' | 'offline';

const POLL_MS = 15000;

/** Polls the local model's status so the screen can show loading / ready / not available. */
export function useModelStatus() {
  const [status, setStatus] = useState<ModelStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setStatus(await assistantApi.modelStatus());
      setError(null);
    } catch (caught) {
      setStatus(null);
      setError(errorMessage(caught));
    } finally {
      setChecked(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

  let state: ModelState = 'checking';
  if (checked) {
    if (status?.reachable && status.model_ready) state = 'ready';
    else if (status?.reachable) state = 'model-missing';
    else state = 'offline';
  }
  return { state, message: status?.message ?? error ?? '', model: status?.model ?? '', refresh };
}
