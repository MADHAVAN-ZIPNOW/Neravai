import type { RagAnswer } from '../ask/types';

/**
 * Answer History: the contract between the screens and the conversations the server stores (see services/history-api.ts and docs/answer-history.md).
 */

/** ask = a document answer (RAG), chat = a general Claude reply, draft = petition drafting. */
export type TurnKind = 'ask' | 'chat' | 'draft';

/** The filter chips. A conversation that holds several kinds of turn matches each of its kinds. */
export type KindFilter = 'all' | TurnKind | 'pinned';

export type MatchedIn = 'title' | 'question' | 'answer';

export interface ConversationSummary {
  /** A string so real chats (numbers) and sample conversations share one type. */
  id: string;
  title: string;
  /** Every kind of turn the conversation contains (never empty). */
  kinds: TurnKind[];
  pinned: boolean;
  /** Latest activity, ISO 8601. */
  updatedAt: string;
  /** The text around the search match, when a search matched inside a question or an answer. */
  snippet: string | null;
  matchedIn: MatchedIn | null;
}

/** One question and what came back. Opening a stored conversation shows these as they were: nothing is asked again. */
export interface StoredTurn {
  id: string;
  kind: TurnKind;
  at: string;
  question: string;
  /** ask: the verified document answer, citations included. */
  answer: RagAnswer | null;
  /** chat and draft: the assistant's text. */
  reply: string | null;
  error: string | null;
}

export interface StoredConversation extends ConversationSummary {
  turns: StoredTurn[];
}

/** What the public share page shows: a title, when the link was made, and the turns (source names only, no quotes). */
export interface SharedConversation {
  title: string;
  sharedAt: string;
  turns: StoredTurn[];
}

export interface HistoryQuery {
  /** Free text: matches titles, drafting messages, questions and answers. */
  q: string;
  filter: KindFilter;
  /** Inclusive local dates, yyyy-mm-dd. */
  from: string | null;
  to: string | null;
  limit: number;
  offset: number;
}

export interface HistoryPage {
  items: ConversationSummary[];
  total: number;
}

/** Whether a conversation has a share link, and which. `token` is the end of the link (/shared/<token>); only the owner ever receives it. */
export interface ShareState {
  shared: boolean;
  token: string | null;
  sharedAt: string | null;
}

export interface HistoryApi {
  list(query: HistoryQuery): Promise<HistoryPage>;
  get(id: string): Promise<StoredConversation>;
  rename(id: string, title: string): Promise<void>;
  setPinned(id: string, pinned: boolean): Promise<void>;
  remove(id: string): Promise<void>;
  getShare(id: string): Promise<ShareState>;
  /** Makes the link, or a new one that replaces (and stops) the old one, showing the conversation as it is now. */
  createShare(id: string): Promise<ShareState>;
  revokeShare(id: string): Promise<void>;
}

export const NO_QUERY: HistoryQuery = { q: '', filter: 'all', from: null, to: null, limit: 200, offset: 0 };
