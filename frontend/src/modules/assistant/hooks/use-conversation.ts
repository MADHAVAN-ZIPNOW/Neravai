import { useCallback, useEffect, useState } from 'react';
import { apiRequest, ApiError } from '../../../lib/api-client';
import { askDocuments } from '../../ask/services/rag-answers-api';
import type { RagAnswer } from '../../ask/types';
import type { StoredTurn } from '../history-types';
import { historyApi } from '../services/history-api';
import type { useChat } from './use-chat';

/**
 * A question answered from the documents ('ask') or a free reply from Claude ('chat'). The server saves each one in the chat's history
 * (see historyApi), so they are still here after a refresh: opening a chat loads them (nothing is asked again).
 */
export interface AskTurn {
  id: string;
  kind: 'ask' | 'chat';
  question: string;
  at: string;
  answer: RagAnswer | null;
  reply: string | null;
  error: string | null;
}

type Intent = 'draft' | 'ask' | 'chat';
interface Turn { role: 'user' | 'assistant'; content: string }
interface Stamped { at: string; turns: Turn[] }
const HISTORY_TURNS = 12;

function replyToChat(message: string, history: Turn[], petition: string | null, model: string, conversationId: number | null): Promise<{ reply: string }> {
  return apiRequest<{ reply: string }>('/api/chat/reply', {
    method: 'POST', body: JSON.stringify({ message, history, petition, model, ...(conversationId ? { conversation_id: String(conversationId) } : {}) }),
  });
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

function routeMessage(message: string, drafting: boolean, model: string, conversationId: number | null): Promise<{ intent: Intent }> {
  return apiRequest<{ intent: Intent }>('/api/chat/intent', {
    method: 'POST', body: JSON.stringify({ message, drafting, model, ...(conversationId ? { conversation_id: String(conversationId) } : {}) }),
  });
}

/** A saved question and answer as the timeline shows them. */
function toAskTurn(turn: StoredTurn): AskTurn {
  return { id: turn.id, kind: turn.kind === 'chat' ? 'chat' : 'ask', question: turn.question, at: turn.at, answer: turn.answer, reply: turn.reply, error: turn.error };
}

/**
 * One conversation, no modes: every message is routed (POST /api/chat/intent) to petition drafting or to a document answer, and both
 * kinds of reply appear in the same timeline. A message sent before any chat exists first creates one, so every question has a conversation to be saved in.
 */
export function useConversation(chat: ReturnType<typeof useChat>, activeId: number | null, createChat: () => Promise<number | null>, model: string) {
  const [askTurns, setAskTurns] = useState<Record<string, AskTurn[]>>({});
  const [routing, setRouting] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [loadingSaved, setLoadingSaved] = useState(false);
  const key = String(activeId ?? 'none');
  const view = chat.detail?.case ?? null;
  const drafting = Boolean(view && (view.petition_type || view.template) && chat.messages.length > 0);

  useEffect(() => {
    if (pending !== null && activeId !== null && chat.detail !== null) {
      setPending(null);
      void chat.send(pending);
    }
  }, [pending, activeId, chat]);

  // Opening a chat: load the questions and answers saved in it. Nothing is asked or generated; a chat already holding turns in this tab keeps them.
  useEffect(() => {
    if (activeId === null) {
      setLoadingSaved(false);
      return undefined;
    }
    let current = true;
    setLoadingSaved(true);
    historyApi.get(String(activeId))
      .then((saved) => {
        const turns = saved.turns.filter((turn) => turn.kind !== 'draft').map(toAskTurn);
        if (current && turns.length > 0) {
          setAskTurns((all) => ((all[String(activeId)] ?? []).length > 0 ? all : { ...all, [String(activeId)]: turns }));
        }
      })
      .catch(() => undefined) // the chat still works; only its saved questions and answers are not shown
      .finally(() => current && setLoadingSaved(false));
    return () => {
      current = false;
    };
  }, [activeId]);

  const ask = useCallback(async (question: string, chatKey: string, kind: 'ask' | 'chat', history: Turn[], petition: string | null, chosen: string, chatId: number | null) => {
    const id = `${Date.now()}`;
    const turn: AskTurn = { id, kind, question, at: new Date().toISOString(), answer: null, reply: null, error: null };
    setAskTurns((all) => ({ ...all, [chatKey]: [...(all[chatKey] ?? []), turn] }));
        let done: AskTurn;
    try {
      done = kind === 'chat' ? { ...turn, reply: (await replyToChat(question, history, petition, chosen, chatId)).reply }
        : { ...turn, answer: await askDocuments(question, chosen, chatId) };
    } catch (error) {
      const message = error instanceof ApiError && error.status === 404 ? 'not_enabled' : error instanceof Error ? error.message : 'failed';
      done = { ...turn, error: message };
    }
    setAskTurns((all) => ({ ...all, [chatKey]: (all[chatKey] ?? []).map((t) => (t.id === id ? done : t)) }));
  }, []);

  const submit = useCallback(async (message: string) => {
    const text = message.trim();
    if (!text || routing || loadingSaved || chat.busy !== 'idle') return;
    setRouting(true);
    let intent: Intent = drafting ? 'draft' : 'ask';
    let chatId = activeId;
    try {
      try {
        intent = (await routeMessage(text, drafting, model, chatId)).intent;
      } catch {
        /* routing failed: keep the obvious default for this chat */
      }
      // a question needs a conversation to be saved in: start one (the same way New chat does) if none is open
      if ((intent === 'ask' || intent === 'chat') && chatId === null) chatId = await createChat();
    } finally {
      setRouting(false);
    }
    if (intent === 'ask' || intent === 'chat') {
      const turnKey = chatId !== null ? String(chatId) : key;
      void ask(text, turnKey, intent, recentHistory(chat.messages, askTurns[key] ?? []), view?.petition_type ?? null, model, chatId);
      return;
    }
    if (activeId !== null) {
      void chat.send(text);
      return;
    }
    const created = await createChat();
    if (created !== null) setPending(text);
  }, [routing, loadingSaved, chat, drafting, ask, key, activeId, createChat, askTurns, view, model]);

  const turns = askTurns[key] ?? [];
  const asking = turns.some((t) => t.answer === null && t.reply === null && t.error === null);
  return { submit, askTurns: turns, busy: routing || asking || loadingSaved || chat.busy !== 'idle' || pending !== null, routing, drafting,
    clearAsk: () => setAskTurns((all) => ({ ...all, [key]: [] })) };
}
