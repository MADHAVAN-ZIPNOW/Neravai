import { apiRequest } from './api-client';

/** One notification = one conversation with a saved answer (shown with its latest question and an answer preview). */
export interface Notification {
  id: string;
  title: string;
  kind: 'ask' | 'chat' | 'issue';
  /** A chat notification: the latest question. A legal-issue update: the headline of the development. */
  question: string;
  /** A chat notification: the answer preview. A legal-issue update: what changed. */
  preview: string;
  hidden: boolean;
  at: string;
  unread: boolean;
  /** Legal-issue updates only: Judgment, Order, Hearing, ... and the page that confirms it. */
  category: string | null;
  source_url: string | null;
  source_name: string | null;
  published_at: string | null;
}

export interface NotificationList {
  items: Notification[];
  unread: number;
}

/** The bell listens for this to reload at once (after something was marked read elsewhere on the screen). */
export const NOTIFICATIONS_CHANGED = 'notifications:changed';

const BASE = '/api/v1/notifications';

export const notificationsApi = {
  list: () => apiRequest<NotificationList>(`${BASE}?limit=20`),
  markRead: (id: string) => apiRequest<{ unread: number }>(`${BASE}/${encodeURIComponent(id)}/read`, { method: 'POST' }),
  markAllRead: () => apiRequest<{ unread: number }>(`${BASE}/read-all`, { method: 'POST' }),
};

/** Marks a conversation read (the page calls it for the conversation on screen) and tells the bell. A failure never disturbs the page. */
export async function markConversationRead(id: number | string): Promise<void> {
  try {
    await notificationsApi.markRead(String(id));
    window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));
  } catch {
    // the bell shows the right state again on its next refresh
  }
}
