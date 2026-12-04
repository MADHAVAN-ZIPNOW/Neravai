import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { assistantApi } from '../services/assistant-api';
import type { CaseChanges, ChatDetail, ChatMessage, Notice } from '../types';

export type Busy = 'idle' | 'loading' | 'sending' | 'generating' | 'saving' | 'exporting';

/** The open chat: its messages, its case, and every action on them. */
export function useChat(chatId: string | null, onListChanged: () => void, model?: string) {
  const [detail, setDetail] = useState<ChatDetail | null>(null);
  const [busy, setBusy] = useState<Busy>('idle');
  const [notice, setNotice] = useState<Notice | null>(null);
  const [pendingText, setPendingText] = useState<ChatMessage | null>(null);
  const latest = useRef<string | null>(chatId);
  latest.current = chatId;
  const modelRef = useRef(model);
  modelRef.current = model;

  const load = useCallback(async (id: string) => {
    try {
      const next = await assistantApi.getChat(id);
      if (latest.current === id) setDetail(next);
    } catch (caught) {
      if (latest.current === id) setNotice({ kind: 'error', text: errorMessage(caught) });
    }
  }, []);

  useEffect(() => {
    setDetail(null);
    setNotice(null);
    setPendingText(null);
    if (chatId === null) return;
    setBusy('loading');
    void load(chatId).finally(() => setBusy('idle'));
  }, [chatId, load]);

  const run = useCallback(
    async (state: Busy, action: () => Promise<void>) => {
      setBusy(state);
      setNotice(null);
      try {
        await action();
      } catch (caught) {
        setNotice({ kind: 'error', text: errorMessage(caught) });
      } finally {
        setBusy('idle');
      }
    },
    [],
  );

  const send = useCallback(
    async (content: string) => {
      if (chatId === null) return;
      setPendingText({ id: 'pending', role: 'user', content, created_at: new Date().toISOString() });
      await run('sending', async () => {
        try {
          await assistantApi.sendMessage(chatId, content, modelRef.current);
        } finally {
          setPendingText(null);
          await load(chatId); // the server keeps the message even when the model fails
          onListChanged();
        }
      });
    },
    [chatId, load, onListChanged, run],
  );

  const clear = useCallback(async () => {
    if (chatId === null) return;
    await run('saving', async () => {
      await assistantApi.clearChat(chatId);
      await load(chatId);
    });
  }, [chatId, load, run]);

  const edit = useCallback(
    async (changes: CaseChanges): Promise<boolean> => {
      if (!detail) return false;
      let saved = false;
      await run('saving', async () => {
        await assistantApi.editCase(detail.case.id, changes);
        saved = true;
        await load(detail.chat.id);
      });
      return saved;
    },
    [detail, load, run],
  );

  const selectTemplate = useCallback(
    async (templateId: string) => {
      if (!detail) return;
      await run('saving', async () => {
        await assistantApi.selectTemplate(detail.case.id, templateId);
        await load(detail.chat.id);
      });
    },
    [detail, load, run],
  );

  const generate = useCallback(async () => {
    if (!detail) return;
    await run('generating', async () => {
      const result = await assistantApi.generate(detail.case.id);
      await load(detail.chat.id);
      setNotice(
        result.pending_sections.length > 0
          ? { kind: 'warn', text: `Draft ready. Still to write by the lawyer: ${result.pending_sections.join(', ')}.` }
          : { kind: 'ok', text: 'Draft ready. You can download it now.' },
      );
    });
  }, [detail, load, run]);

  const download = useCallback(async (format: 'docx' | 'pdf' = 'docx') => {
    const documentId = detail?.case.latest_document_id;
    if (!documentId) return;
    await run('exporting', () => assistantApi.downloadDocument(documentId, format));
  }, [detail, run]);

  const messages = detail ? (pendingText ? [...detail.messages, pendingText] : detail.messages) : [];
  return { detail, messages, busy, notice, dismissNotice: () => setNotice(null), send, clear, edit, selectTemplate, generate, download };
}
