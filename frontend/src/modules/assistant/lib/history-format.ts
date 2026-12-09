import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';
import { H } from '../history-labels';

/** "Today · 3:15 PM", "Yesterday · 9:02 AM" or "12 Nov · 4:40 PM" (the year is added for an earlier year). */
export function when(iso: string): string {
  const date = new Date(iso);
  const now = new Date();
  const time = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const dayDiff = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
    - new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()) / 86_400_000);
  if (dayDiff === 0) return `${text(CHAT.today)} · ${time}`;
  if (dayDiff === 1) return `${text(H.yesterday)} · ${time}`;
  const day = date.toLocaleDateString([], date.getFullYear() === now.getFullYear() ? { day: 'numeric', month: 'short' } : { day: 'numeric', month: 'short', year: 'numeric' });
  return `${day} · ${time}`;
}

/** A conversation title as shown: real chat titles use underscores ("divorce_petition #4"). */
export const displayTitle = (title: string) => title.replace(/_/g, ' ');
