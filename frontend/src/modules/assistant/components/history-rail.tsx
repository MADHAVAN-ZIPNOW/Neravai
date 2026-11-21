import { useState } from 'react';
import { PagedList } from '../../../ui/paged-list';
import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';
import type { ChatSummary } from '../types';

const ROW_HEIGHT = 48;
const STORE = 'chat-rail-open';

function when(iso: string): string {
  const date = new Date(iso);
  const today = new Date().toDateString() === date.toDateString();
  const time = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return today ? `${text(CHAT.today)} · ${time}` : `${date.toLocaleDateString([], { day: 'numeric', month: 'short' })} · ${time}`;
}

function startOpen(): boolean {
  try {
    return localStorage.getItem(STORE) !== 'closed';
  } catch {
    return true;
  }
}

function PlusIcon() {
  return <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden><path d="M12 5v14M5 12h14" /></svg>;
}

function RailIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
      <rect x="3" y="4" width="18" height="16" rx="2.5" /><path d="M9 4v16" />
    </svg>
  );
}

/** Chat history as a slim, collapsible rail (Copilot style): new chat on top, then the chats, newest first. */
export function HistoryRail({ chats, activeId, busy, onSelect, onNew }: {
  chats: ChatSummary[]; activeId: number | null; busy: boolean; onSelect: (id: number) => void; onNew: () => void;
}) {
  const [open, setOpen] = useState(startOpen);
  const toggle = () => {
    setOpen((value) => {
      try {
        localStorage.setItem(STORE, value ? 'closed' : 'open');
      } catch {
        /* keep for this tab only */
      }
      return !value;
    });
  };

  return (
    <aside className={`hidden min-h-0 shrink-0 flex-col border-r border-[#edebe9] bg-[#faf9f8] transition-[width] lg:flex ${open ? 'w-64' : 'w-14'}`}>
      <div className={`flex shrink-0 items-center gap-1 p-2 ${open ? 'justify-between' : 'flex-col'}`}>
        <button type="button" onClick={toggle} aria-label={text(open ? CHAT.collapse : CHAT.expand)} title={text(open ? CHAT.collapse : CHAT.expand)}
          className="flex h-9 w-9 items-center justify-center rounded-md text-[#605e5c] hover:bg-[#edebe9]">
          <RailIcon />
        </button>
        <button type="button" onClick={onNew} disabled={busy} title={text(CHAT.newChat)}
          className={`flex h-9 items-center justify-center gap-1.5 rounded-md text-sm font-semibold text-[#0078d4] hover:bg-[#eff6fc] disabled:opacity-50 ${open ? 'px-3' : 'w-9'}`}>
          <PlusIcon />
          {open && text(CHAT.newChat).replace('+ ', '')}
        </button>
      </div>
      {open && (
        <div className="flex min-h-0 flex-1 flex-col px-2 pb-2">
          <p className="mb-1 shrink-0 px-2 text-[11px] font-semibold uppercase tracking-wide text-[#a19f9d]">{text(CHAT.chats)}</p>
          <div className="min-h-0 flex-1">
            <PagedList
              items={chats}
              itemHeight={ROW_HEIGHT}
              rowKey={(chat) => chat.id}
              empty={<p className="px-2 text-xs text-[#605e5c]">{text(CHAT.noChats)}</p>}
              renderItem={(chat) => {
                const active = chat.id === activeId;
                return (
                  <button type="button" onClick={() => onSelect(chat.id)} aria-current={active ? 'true' : undefined}
                    className={`relative flex h-full w-full flex-col justify-center overflow-hidden rounded-md px-3 text-left transition ${active ? 'bg-white shadow-sm ring-1 ring-[#e1dfdd]' : 'hover:bg-[#edebe9]'}`}>
                    {active && <span className="absolute inset-y-2.5 left-0 w-[3px] rounded-full bg-[#0078d4]" aria-hidden />}
                    <span className={`truncate text-[13px] capitalize ${active ? 'font-semibold text-[#201f1e]' : 'text-[#323130]'}`}>{chat.title.replace(/_/g, ' ')}</span>
                    <span className="truncate text-[11px] text-[#a19f9d]">{when(chat.updated_at)}</span>
                  </button>
                );
              }}
            />
          </div>
        </div>
      )}
    </aside>
  );
}
