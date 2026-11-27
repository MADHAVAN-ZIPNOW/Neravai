import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { NO_QUERY, type ConversationSummary } from '../history-types';
import { historyApi } from '../services/history-api';

/**
 * The conversations the sidebar lists, and the actions on them. They come from `historyApi`: the user's own saved conversations (GET /api/v1/history,
 * newest activity first). Every action changes the server first and then reloads the list, so the sidebar always shows what is really stored.
 */
export function useHistory() {
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setItems((await historyApi.list(NO_QUERY)).items);
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const rename = useCallback(async (id: string, title: string) => {
    await historyApi.rename(id, title);
    await reload();
  }, [reload]);
  const setPinned = useCallback(async (id: string, pinned: boolean) => {
    await historyApi.setPinned(id, pinned);
    await reload();
  }, [reload]);
  const remove = useCallback(async (id: string) => {
    await historyApi.remove(id);
    await reload();
  }, [reload]);

  return { items, loading, error, reload, rename, setPinned, remove };
}
