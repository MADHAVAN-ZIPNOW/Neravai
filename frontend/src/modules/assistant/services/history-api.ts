import { apiRequest, buildQuery } from '../../../lib/api-client';
import type { RagAnswer } from '../../ask/types';
import type { ConversationSummary, HistoryApi, HistoryQuery, MatchedIn, ShareState, StoredConversation, StoredTurn, TurnKind } from '../history-types';

/** The shapes /api/v1/history returns (snake_case, like the rest of the API). */
interface ApiSummary {
  id: string;
  title: string;
  kinds: TurnKind[];
  pinned: boolean;
  updated_at: string;
  snippet: string | null;
  matched_in: MatchedIn | null;
}

interface ApiTurn {
  id: string;
  kind: TurnKind;
  at: string;
  question: string;
  answer: RagAnswer | null;
  reply: string | null;
  error: string | null;
}

interface ApiShare {
  shared: boolean;
  token: string | null;
  shared_at: string | null;
}

const toShare = (share: ApiShare): ShareState => ({ shared: share.shared, token: share.token, sharedAt: share.shared_at });

const toSummary = (item: ApiSummary): ConversationSummary => ({
  id: item.id, title: item.title, kinds: item.kinds, pinned: item.pinned, updatedAt: item.updated_at, snippet: item.snippet, matchedIn: item.matched_in,
});

/** The instant a local calendar day (yyyy-mm-dd) starts, `plusDays` later if asked: the server compares real instants, so "today" means the user's today. */
function localDayStart(day: string, plusDays = 0): string {
  const [year, month, date] = day.split('-').map(Number);
  return new Date(year, month - 1, date + plusDays).toISOString();
}

const url = (id: string) => `/api/v1/history/${encodeURIComponent(id)}`;
const patch = (id: string, body: { title?: string; pinned?: boolean }) =>
  apiRequest<ApiSummary>(url(id), { method: 'PATCH', body: JSON.stringify(body) }).then(() => undefined);

/**
 * Answer History: the signed-in user's own conversations from /api/v1/history, stored in the existing chat tables. Search covers titles, drafting
 * messages and the questions and answers saved there; the date range, the kind filter and paging are done by the database.
 */
export const historyApi: HistoryApi = {
  async list(query: HistoryQuery) {
    const page = await apiRequest<{ items: ApiSummary[]; total: number }>(`/api/v1/history${buildQuery({
      q: query.q.trim().slice(0, 200),
      filter: query.filter === 'all' ? undefined : query.filter,
      from: query.from ? localDayStart(query.from) : undefined,
      to: query.to ? localDayStart(query.to, 1) : undefined, // the end day is included: the range stops at the start of the next day
      limit: query.limit,
      offset: query.offset,
    })}`);
    return { items: page.items.map(toSummary), total: page.total };
  },

  async get(id: string): Promise<StoredConversation> {
    const conversation = await apiRequest<ApiSummary & { turns: ApiTurn[] }>(url(id));
    const turns: StoredTurn[] = conversation.turns.map((turn) => ({ ...turn }));
    return { ...toSummary(conversation), turns };
  },

  rename: (id: string, title: string) => patch(id, { title }),
  setPinned: (id: string, pinned: boolean) => patch(id, { pinned }),
  remove: (id: string) => apiRequest<void>(url(id), { method: 'DELETE' }),

  getShare: (id: string) => apiRequest<ApiShare>(`${url(id)}/share`).then(toShare),
  createShare: (id: string) => apiRequest<ApiShare>(`${url(id)}/share`, { method: 'POST' }).then(toShare),
  revokeShare: (id: string) => apiRequest<void>(`${url(id)}/share`, { method: 'DELETE' }),
};
