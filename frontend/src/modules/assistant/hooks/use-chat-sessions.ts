import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { assistantApi } from '../services/assistant-api';
import type { ChatSummary } from '../types';

export function useChatSessions() {
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setChats(await assistantApi.listChats());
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

  const create = useCallback(async (): Promise<ChatSummary | null> => {
    try {
      const chat = await assistantApi.createChat();
      await reload();
      return chat;
    } catch (caught) {
      setError(errorMessage(caught));
      return null;
    }
  }, [reload]);

  return { chats, loading, error, reload, create };
}
