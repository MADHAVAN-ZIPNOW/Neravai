import { useCallback, useEffect, useState } from 'react';
import { apiRequest, ApiError } from '../../../lib/api-client';
import { askDocuments } from '../../ask/services/rag-answers-api';
import type { RagAnswer } from '../../ask/types';
import type { useChat } from './use-chat';

/**
 * A question answered from the documents ('ask') or a free reply from Claude ('chat'). Kept in this browser tab only (the server
 * stores petition chats, not these turns).
 */
export interface AskTurn {
  id: string;
  kind: 'ask' | 'chat';
  question: string;
  at: string;
  answer: RagAnswer | null;
  reply: string | null;
  /** For a 'chat' reply: 'web' = Claude searched the web for it, 'model' = Claude's own knowledge. */
  source: 'web' | 'model' | null;
  error: string | null;
}

type Intent = 'draft' | 'ask' | 'chat';
interface Turn { role: 'user' | 'assistant'; content: string }
interface Stamped { at: string; turns: Turn[] }
const HISTORY_TURNS = 12;

/** chatId: answer from the documents attached in that chat (read as text by the server; no search, no web). */
function replyToChat(message: string, history: Turn[], petition: string | null, model: string, fast: boolean, chatId: number | null = null): Promise<{ reply: string; source?: 'web' | 'model' }> {
  return apiRequest<{ reply: string; source?: 'web' | 'model' }>('/api/chat/reply', { method: 'POST', body: JSON.stringify({ message, history, petition, model, fast, ...(chatId !== null ? { chat_id: chatId } : {}) }) });
}

/** The recent conversation (petition messages and this tab's turns, oldest first), so Claude replies to the moment. */
function recentHistory(messages: { role: string; content: string; created_at: string }[], turns: AskTurn[]): Turn[] {
  const stored: Stamped[] = messages.map((m) => ({ at: m.created_at, turns: [{ role: m.role === 'user' ? 'user' : 'assistant', content: m.content }] }));
  const local: Stamped[] = turns.map((t) => {
    const answer = t.reply ?? t.answer?.answer ?? '';
    return { at: t.at, turns: answer ? [{ role: 'user', content: t.question }, { role: 'assistant', content: answer }] : [{ role: 'user', content: t.question }] };
  });
  return [...stored, ...local].sort((a, b) => a.at.localeCompare(b.at)).flatMap((s) => s.turns).filter((t) => t.content.trim()).slice(-HISTORY_TURNS);
}

function routeMessage(message: string, drafting: boolean, model: string, fast: boolean): Promise<{ intent: Intent }> {
  return apiRequest<{ intent: Intent }>('/api/chat/intent', { method: 'POST', body: JSON.stringify({ message, drafting, model, fast }) });
}

/**
 * One conversation, no modes: every message is routed (POST /api/chat/intent) to petition drafting or to a document answer, and both
 * kinds of reply appear in the same timeline. A message sent before any chat exists first creates one.
 */
export function useConversation(chat: ReturnType<typeof useChat>, activeId: number | null, createChat: () => Promise<number | null>, model: string,
  /** Set while this chat has an attached document and the answer is limited to it: questions are answered by Claude from the document's text. */
  documentChatId: number | null = null) {
  const [askTurns, setAskTurns] = useState<Record<string, AskTurn[]>>({});
  const [routing, setRouting] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const key = String(activeId ?? 'none');
  const view = chat.detail?.case ?? null;
  const drafting = Boolean(view && (view.petition_type || view.template) && chat.messages.length > 0);

  useEffect(() => {
    if (pending !== null && activeId !== null && chat.detail !== null) {
      setPending(null);
      void chat.send(pending);
    }
  }, [pending, activeId, chat]);

  const ask = useCallback(async (question: string, chatKey: string, kind: 'ask' | 'chat', history: Turn[], petition: string | null, chosen: string, fast: boolean, scopeChatId: number | null) => {
    const id = `${Date.now()}`;
    const fromDocument = scopeChatId !== null;  // an attached document: Claude answers from its text, so it is shown as a reply, not a search answer
    if (fromDocument) kind = 'chat';
    const turn: AskTurn = { id, kind, question, at: new Date().toISOString(), answer: null, reply: null, source: null, error: null };
    setAskTurns((all) => ({ ...all, [chatKey]: [...(all[chatKey] ?? []), turn] }));
    let done: AskTurn;
    try {
      if (kind === 'chat') {
        const result = await replyToChat(question, history, petition, chosen, fast, scopeChatId);
        done = { ...turn, reply: result.reply, source: result.source ?? 'model' };
      } else {
        done = { ...turn, answer: await askDocuments(question, chosen) };
      }
    } catch (error) {
      const message = error instanceof ApiError && error.status === 404 ? 'not_enabled' : error instanceof Error ? error.message : 'failed';
      done = { ...turn, error: message };
    }
    setAskTurns((all) => ({ ...all, [chatKey]: (all[chatKey] ?? []).map((t) => (t.id === id ? done : t)) }));
  }, []);

  /** `fast` is for the voice mode: shorter spoken-style replies and a quicker routing step. */
  const submit = useCallback(async (message: string, fast = false) => {
    const text = message.trim();
    if (!text || routing || chat.busy !== 'idle') return;
    setRouting(true);
    let intent: Intent = drafting ? 'draft' : 'ask';
    try {
      intent = (await routeMessage(text, drafting, model, fast)).intent;
    } catch {
      /* routing failed: keep the obvious default for this chat */
    } finally {
      setRouting(false);
    }
    if (intent === 'ask' || intent === 'chat') {
      void ask(text, key, intent, recentHistory(chat.messages, askTurns[key] ?? []), view?.petition_type ?? null, model, fast, documentChatId);
      return;
    }
    if (activeId !== null) {
      void chat.send(text);
      return;
    }
    const created = await createChat();
    if (created !== null) setPending(text);
  }, [routing, chat, drafting, ask, key, activeId, createChat, askTurns, view, model, documentChatId]);

  const turns = askTurns[key] ?? [];
  const asking = turns.some((t) => t.answer === null && t.reply === null && t.error === null);
  return { submit, askTurns: turns, busy: routing || asking || chat.busy !== 'idle' || pending !== null, routing, drafting,
    clearAsk: () => setAskTurns((all) => ({ ...all, [key]: [] })) };
}
