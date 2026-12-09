import { useCallback, useEffect, useState } from 'react';
import { apiRequest, ApiError } from '../../../lib/api-client';
import { desktopBridge } from '../../../lib/desktop-bridge';
import { asksForLocalFile, asksForWebSearch } from '../../../lib/desktop-intent';
import { fileName, folderOf, getFocusFile } from '../../../lib/focus-file';
import { getProjectFolder } from '../../../lib/project-folder';
import { askDocuments } from '../../ask/services/rag-answers-api';
import type { RagAnswer } from '../../ask/types';
import type { StoredTurn } from '../history-types';
import { historyApi } from '../services/history-api';
import type { useChat } from './use-chat';
import { useProjectAgent, type Scope } from './use-project-agent';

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
  /** For a 'chat' reply: 'web' = Claude searched the web for it, 'model' = Claude's own knowledge. */
  source: 'web' | 'model' | null;
  error: string | null;
  /** Working in the project folder: what the AI did, one line each (looked in, read, edited...). */
  activity?: string[];
  /** A slow step in progress, e.g. "Reading page 3 of 8 with OCR…". */
  status?: string;
}

type Intent = 'draft' | 'ask' | 'chat';
interface Turn { role: 'user' | 'assistant'; content: string }
interface Stamped { at: string; turns: Turn[] }
const HISTORY_TURNS = 12;

/** documentChatId: answer from the documents attached in that chat (read as text by the server; no search, no web). */
function replyToChat(message: string, history: Turn[], petition: string | null, model: string, conversationId: string | null, fast: boolean, documentChatId: string | null = null): Promise<{ reply: string; source?: 'web' | 'model' }> {
  return apiRequest<{ reply: string; source?: 'web' | 'model' }>('/api/chat/reply', {
    method: 'POST', body: JSON.stringify({ message, history, petition, model, fast, ...(conversationId ? { conversation_id: String(conversationId) } : {}), ...(documentChatId !== null ? { chat_id: documentChatId } : {}) }),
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

function routeMessage(message: string, drafting: boolean, model: string, conversationId: string | null, fast: boolean): Promise<{ intent: Intent }> {
  return apiRequest<{ intent: Intent }>('/api/chat/intent', {
    method: 'POST', body: JSON.stringify({ message, drafting, model, fast, ...(conversationId ? { conversation_id: String(conversationId) } : {}) }),
  });
}

/** A saved question and answer as the timeline shows them. */
function toAskTurn(turn: StoredTurn): AskTurn {
  return { id: turn.id, kind: turn.kind === 'chat' ? 'chat' : 'ask', question: turn.question, at: turn.at, answer: turn.answer, reply: turn.reply, source: null, error: turn.error };
}

/**
 * One conversation, no modes: every message is routed (POST /api/chat/intent) to petition drafting or to a document answer, and both
 * kinds of reply appear in the same timeline. A message sent before any chat exists first creates one, so every question has a conversation to be saved in.
 */
export function useConversation(chat: ReturnType<typeof useChat>, activeId: string | null, createChat: () => Promise<string | null>, model: string,
  /** Set while this chat has an attached document and the answer is limited to it: questions are answered by Claude from the document's text. */
  documentChatId: string | null = null) {
  const [askTurns, setAskTurns] = useState<Record<string, AskTurn[]>>({});
  const [routing, setRouting] = useState(false);
  /** The message being routed: shown at once as the user's bubble, so the question never disappears while Claude decides what to do with it. */
  const [routingQuestion, setRoutingQuestion] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [loadingSaved, setLoadingSaved] = useState(false);
  const agent = useProjectAgent(desktopBridge());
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

  const ask = useCallback(async (question: string, chatKey: string, kind: 'ask' | 'chat', history: Turn[], petition: string | null, chosen: string, chatId: string | null, fast: boolean, scopeChatId: string | null) => {
    const id = `${Date.now()}`;
    const fromDocument = scopeChatId !== null;  // an attached document: Claude answers from its text, so it is shown as a reply, not a search answer
    if (fromDocument) kind = 'chat';
    const turn: AskTurn = { id, kind, question, at: new Date().toISOString(), answer: null, reply: null, source: null, error: null };
    setAskTurns((all) => ({ ...all, [chatKey]: [...(all[chatKey] ?? []), turn] }));
        let done: AskTurn;
    try {
      if (kind === 'chat') {
        const result = await replyToChat(question, history, petition, chosen, chatId, fast, scopeChatId);
        done = { ...turn, reply: result.reply, source: result.source ?? 'model' };
      } else {
        done = { ...turn, answer: await askDocuments(question, chosen, chatId) };
      }
    } catch (error) {
      const message = error instanceof ApiError && error.status === 404 ? 'not_enabled' : error instanceof Error ? error.message : 'failed';
      done = { ...turn, error: message };
    }
    setAskTurns((all) => ({ ...all, [chatKey]: (all[chatKey] ?? []).map((t) => (t.id === id ? done : t)) }));
  }, []);

  /** A message about files on this PC: Claude works on the chosen folder or confirmed file (or first finds the file), asking the user before it changes anything. */
  const work = useCallback(async (question: string, chatKey: string, scope: Scope, history: Turn[], chosen: string) => {
    const id = `${Date.now()}`;
    const turn: AskTurn = { id, kind: 'chat', question, at: new Date().toISOString(), answer: null, reply: null, source: null, error: null, activity: [] };
    const patch = (changes: Partial<AskTurn>) => setAskTurns((all) => ({ ...all, [chatKey]: (all[chatKey] ?? []).map((t) => (t.id === id ? { ...t, ...changes } : t)) }));
    setAskTurns((all) => ({ ...all, [chatKey]: [...(all[chatKey] ?? []), turn] }));
    const lines: string[] = [];
    try {
      const name = scope.only ? `one file, ${fileName(scope.only)}` : scope.root ? `a folder named ${fileName(scope.root)}` : '';
      const reply = await agent.run(scope, name, question, history, chosen, (line) => { lines.push(line); patch({ activity: [...lines], status: undefined }); },
        (status) => patch({ status }));
      patch({ reply, activity: [...lines], status: undefined });
    } catch (error) {
      patch({ error: error instanceof Error ? error.message : 'failed', activity: [...lines], status: undefined });
    }
  }, [agent]);

  /** `fast` is for the voice mode: shorter spoken-style replies and a quicker routing step. */
  const submit = useCallback(async (message: string, fast = false) => {
    const text = message.trim();
    if (!text || routing || loadingSaved || chat.busy !== 'idle') return;
    const file = fast ? null : getFocusFile();
    const folder = fast ? null : getProjectFolder();
    // A chosen folder or confirmed file, or a request to find a file on this PC, goes to Claude working on the PC (not to documents / petitions).
    if (!fast && desktopBridge() && (file || folder || asksForLocalFile(text) || asksForWebSearch(text))) {
      const scope: Scope = file ? { root: folderOf(file), only: file } : { root: folder, only: null };
      void work(text, key, scope, recentHistory(chat.messages, askTurns[key] ?? []), model);
      return;
    }
    setRouting(true);
    setRoutingQuestion(text);
    let intent: Intent = drafting ? 'draft' : 'ask';
    let chatId = activeId;
    try {
      try {
        intent = (await routeMessage(text, drafting, model, chatId, fast)).intent;
      } catch {
        /* routing failed: keep the obvious default for this chat */
      }
      // a question needs a conversation to be saved in: start one (the same way New chat does) if none is open
      if ((intent === 'ask' || intent === 'chat') && chatId === null) chatId = await createChat();
    } finally {
      setRouting(false);
    }
    // the turn (with its question) is added by ask() or chat.send() below; keep the bubble until that has happened
    const clearQuestion = () => setRoutingQuestion(null);
    if (intent === 'ask' || intent === 'chat') {
      const turnKey = chatId !== null ? String(chatId) : key;
      clearQuestion();
      void ask(text, turnKey, intent, recentHistory(chat.messages, askTurns[key] ?? []), view?.petition_type ?? null, model, chatId, fast, documentChatId);
      return;
    }
    if (activeId !== null) {
      clearQuestion();
      void chat.send(text);
      return;
    }
    const created = await createChat();
    clearQuestion();
    if (created !== null) setPending(text);
  }, [routing, loadingSaved, chat, drafting, ask, work, key, activeId, createChat, askTurns, view, model, documentChatId]);

  const turns = askTurns[key] ?? [];
  const asking = turns.some((t) => t.answer === null && t.reply === null && t.error === null);
  return { submit, routingQuestion, permission: agent.permission, decidePermission: agent.decide, finding: agent.finding, choose: agent.choose, askTurns: turns, busy: routing || asking || loadingSaved || chat.busy !== 'idle' || pending !== null, routing, drafting,
    clearAsk: () => setAskTurns((all) => ({ ...all, [key]: [] })) };
}
