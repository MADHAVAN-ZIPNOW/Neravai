import { useCallback, useEffect, useMemo, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { usePolledData } from '../../template-builder/hooks/use-polled-data';
import { chatDocumentsApi, type ChatDocument, type UploadRules } from '../services/chat-documents-api';

/** A file on its way to the server (or refused before it left): shown in the strip until the server lists it. */
export interface LocalUpload {
  key: string;
  name: string;
  percent: number;
  error: string | null;
}

const extensionOf = (name: string) => (name.includes('.') ? name.slice(name.lastIndexOf('.')).toLowerCase() : '');

/** The documents attached in this chat: the rules (read from the server), upload with progress, and the list the server keeps for the chat. */
export function useChatDocuments(chatId: string | null) {
  const [rules, setRules] = useState<UploadRules | null>(null);
  const [local, setLocal] = useState<LocalUpload[]>([]);
  const [limit, setLimit] = useState(true);
  const polled = usePolledData(
    () => (chatId === null ? Promise.resolve({ items: [] as ChatDocument[] }) : chatDocumentsApi.list(chatId)),
    (data) => data.items.some((item) => item.status === 'waiting' || item.status === 'processing'),
    chatId,
  );
  const documents = useMemo(() => polled.data?.items ?? [], [polled.data]);

  useEffect(() => {
    let live = true;
    chatDocumentsApi.rules().then((value) => live && setRules(value)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => setLocal([]), [chatId]);

  const patch = useCallback((key: string, change: Partial<LocalUpload>) => setLocal((all) => all.map((u) => (u.key === key ? { ...u, ...change } : u))), []);

  const upload = useCallback(
    async (file: File) => {
      if (chatId === null) return;
      const key = `${Date.now()}-${file.name}`;
      setLocal((all) => [...all, { key, name: file.name, percent: 0, error: null }]);
      if (rules) {
        const refusal = !rules.extensions.includes(extensionOf(file.name)) ? rules.messages.type
          : file.size > rules.max_bytes ? rules.messages.size
          : file.size === 0 ? 'The file is empty. Choose a file that has content.'
          : documents.length >= rules.max_files_per_chat ? `A chat can hold ${rules.max_files_per_chat} documents. Start a new chat for more.` : null;
        if (refusal) return patch(key, { error: refusal, percent: 100 });
      }
      try {
        await chatDocumentsApi.upload(chatId, file, (percent) => patch(key, { percent }));
        setLocal((all) => all.filter((u) => u.key !== key));
        polled.reload();
      } catch (caught) {
        patch(key, { error: errorMessage(caught), percent: 100 });
      }
    },
    [chatId, rules, documents.length, patch, polled],
  );

  const readyCount = documents.filter((d) => d.status === 'ready').length;
  return {
    rules, documents, local, upload, reload: polled.reload,
    dismiss: (key: string) => setLocal((all) => all.filter((u) => u.key !== key)),
    readyCount,
    /** The answer comes from this chat's attached documents while any is attached and the switch is on. */
    scoped: limit && readyCount > 0,
    limit, setLimit,
  };
}

export type ChatDocuments = ReturnType<typeof useChatDocuments>;
