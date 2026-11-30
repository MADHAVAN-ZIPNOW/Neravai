import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useUiLanguage } from '../hooks/ui-language';
import { errorMessage } from '../lib/api-client';
import { NOTIFICATIONS_CHANGED, notificationsApi, type Notification, type NotificationList } from '../lib/notifications-api';
import { text, type Label } from '../modules/ask/labels';
import { displayTitle, when } from '../modules/assistant/lib/history-format';

const REFRESH_MS = 30_000;

const L: Record<string, Label> = {
  title: { en: 'Notifications', ta: 'அறிவிப்புகள்' },
  markAll: { en: 'Mark all as read', ta: 'அனைத்தையும் படித்ததாகக் குறி' },
  empty: { en: 'No notifications yet', ta: 'அறிவிப்புகள் இல்லை' },
  emptyHint: { en: 'New answers to your questions and important new legal developments will appear here.', ta: 'உங்கள் கேள்விகளுக்கான புதிய பதில்களும் முக்கியமான புதிய சட்ட நிகழ்வுகளும் இங்கே தோன்றும்.' },
  failed: { en: 'Notifications could not be loaded', ta: 'அறிவிப்புகளை ஏற்ற முடியவில்லை' },
  unread: { en: 'unread', ta: 'படிக்காதவை' },
  asked: { en: 'You asked', ta: 'நீங்கள் கேட்டது' },
  source: { en: 'Source', ta: 'ஆதாரம்' },
};

/** Microsoft 365 style bell for the top bar: unread count, and a card listing the latest answers; a click reopens that conversation. Refreshes every 30 s and on focus. */
export function NotificationBell() {
  useUiLanguage();
  const navigate = useNavigate();
  const [list, setList] = useState<NotificationList>({ items: [], unread: 0 });
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setList(await notificationsApi.list());
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), REFRESH_MS);
    const refresh = () => void load();
    const onVisible = () => { if (document.visibilityState === 'visible') void load(); };
    window.addEventListener('focus', refresh);
    window.addEventListener(NOTIFICATIONS_CHANGED, refresh);
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', refresh);
      window.removeEventListener(NOTIFICATIONS_CHANGED, refresh);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [load]);

  useEffect(() => {
    if (!open) return undefined;
    const close = (event: MouseEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  const openConversation = async (item: Notification) => {
    setOpen(false);
    if (item.unread) {
      setList((current) => ({ unread: Math.max(0, current.unread - 1), items: current.items.map((i) => (i.id === item.id ? { ...i, unread: false } : i)) }));
      try {
        await notificationsApi.markRead(item.id);
      } catch {
        // the next refresh shows the stored state
      }
    }
    if (item.kind === 'issue') {
      if (item.source_url && /^https?:\/\//i.test(item.source_url)) window.open(item.source_url, '_blank', 'noopener,noreferrer');
    } else {
      navigate(`/assistant?chat=${item.id}`);
    }
    void load();
  };

  const markAll = async () => {
    try {
      await notificationsApi.markAllRead();
    } finally {
      void load();
    }
  };

  const count = list.unread > 99 ? '99+' : String(list.unread);
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`${text(L.title)}${list.unread > 0 ? `: ${list.unread} ${text(L.unread)}` : ''}`}
        title={text(L.title)}
        className={`relative flex h-8 w-8 items-center justify-center rounded-full text-[#323130] transition hover:bg-[#f3f2f1] ${open ? 'bg-[#f3f2f1]' : ''}`}
      >
        <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M10 2.5a4.5 4.5 0 0 0-4.5 4.5v2.2c0 .8-.3 1.5-.8 2.1l-.9 1.1c-.5.6-.1 1.6.7 1.6h11c.8 0 1.2-1 .7-1.6l-.9-1.1a3.2 3.2 0 0 1-.8-2.1V7A4.5 4.5 0 0 0 10 2.5z" />
          <path d="M8 16a2 2 0 0 0 4 0" />
        </svg>
        {list.unread > 0 && (
          <span data-testid="notification-count" className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#c50f1f] px-1 text-[10px] font-semibold leading-none text-white">
            {count}
          </span>
        )}
      </button>
      {open && (
        <div role="dialog" aria-label={text(L.title)} className="absolute right-0 top-10 z-30 w-[22rem] max-w-[calc(100vw-1.5rem)] overflow-hidden rounded-xl border border-[#e1dfdd] bg-white shadow-[0_8px_24px_rgba(0,0,0,0.14)]">
          <div className="flex items-center justify-between border-b border-[#edebe9] px-4 py-2.5">
            <p className="text-sm font-semibold text-[#201f1e]">{text(L.title)}</p>
            <button type="button" onClick={() => void markAll()} disabled={list.unread === 0}
              className="text-xs font-medium text-[#0f6cbd] hover:underline disabled:cursor-default disabled:text-[#a19f9d] disabled:no-underline">
              {text(L.markAll)}
            </button>
          </div>
          <div className="max-h-[26rem] overflow-y-auto">
            {error && list.items.length === 0 ? (
              <p className="px-4 py-6 text-center text-sm text-[#a4262c]">{text(L.failed)}</p>
            ) : list.items.length === 0 ? (
              <div className="px-4 py-8 text-center">
                <p className="text-sm font-medium text-[#201f1e]">{text(L.empty)}</p>
                <p className="mt-1 text-xs text-[#605e5c]">{text(L.emptyHint)}</p>
              </div>
            ) : (
              <ul>
                {list.items.map((item) => (
                  <li key={item.id}>
                    <button type="button" onClick={() => void openConversation(item)}
                      className={`flex w-full gap-3 border-b border-[#f3f2f1] px-4 py-3 text-left hover:bg-[#f3f2f1] ${item.unread ? 'bg-[#f5faff]' : ''}`}>
                      <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${item.unread ? 'bg-[#0f6cbd]' : 'bg-transparent'}`} aria-label={item.unread ? text(L.unread) : undefined} />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[11px] text-[#605e5c]">
                          {item.kind === 'issue' ? `${displayTitle(item.title)}${item.category ? ` · ${item.category}` : ''}` : `${displayTitle(item.title)} · ${when(item.at)}`}
                        </span>
                        <span className={`mt-0.5 block text-[13px] text-[#201f1e] ${item.kind === 'issue' ? 'line-clamp-2' : 'truncate'} ${item.unread ? 'font-semibold' : 'font-medium'}`}>
                          {item.kind === 'issue' ? item.question : `${text(L.asked)}: ${item.question}`}
                        </span>
                        <span className={`mt-0.5 line-clamp-3 block text-xs ${item.hidden ? 'italic text-[#835b00]' : 'text-[#605e5c]'}`}>{item.preview}</span>
                        {item.kind === 'issue' && (
                          <span className="mt-1 block truncate text-[11px] text-[#0f6cbd]">
                            {text(L.source)}: {item.source_name ?? ''}{item.published_at ? ` · ${item.published_at}` : ''} ↗
                          </span>
                        )}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
