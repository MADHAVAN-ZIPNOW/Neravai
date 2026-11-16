import { useState } from 'react';
import { formatDateTime } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { PagedList } from '../../../ui/paged-list';
import { EmptyView } from '../../../ui/view-states';
import { text, CHAT_ROW_HEIGHT, LABELS } from '../labels';
import type { ChatSummary } from '../types';

interface ChatSidebarProps {
  chats: ChatSummary[];
  activeId: number | null;
  disabled: boolean;
  onSelect: (id: number) => void;
  onNew: () => void;
}

/** The user's own chats, newest first, as many as fit; Prev/Next for the rest. */
export function ChatSidebar({ chats, activeId, disabled, onSelect, onNew }: ChatSidebarProps) {
  const [open, setOpen] = useState(true);
  return (
    <section aria-label={text(LABELS.sessions)} className="flex h-full min-h-0 flex-col border-t border-slate-200 pt-3">
      <Button onClick={onNew} disabled={disabled} className="mb-2 w-full shrink-0" aria-label={text(LABELS.newChat)}>
        + {text(LABELS.newChat)}
      </Button>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="mb-1 flex min-h-11 w-full shrink-0 items-center justify-between rounded-md px-2 text-sm font-semibold text-slate-800 hover:bg-slate-200"
      >
        <span>
          {text(LABELS.sessions)} ({chats.length})
        </span>
        <span aria-hidden="true">{open ? '▾' : '▸'}</span>
      </button>
      <div className={open ? 'min-h-0 flex-1' : 'hidden'}>
        <PagedList
          items={chats}
          itemHeight={CHAT_ROW_HEIGHT}
          rowKey={(chat) => chat.id}
          empty={<EmptyView title={text(LABELS.sessions)} hint={text(LABELS.emptyChat)} />}
          renderItem={(chat) => (
            <button
              type="button"
              onClick={() => onSelect(chat.id)}
              aria-current={chat.id === activeId ? 'true' : undefined}
              className={`flex h-full w-full flex-col justify-center overflow-hidden rounded-md px-2 text-left ${chat.id === activeId ? 'bg-violet-100' : 'hover:bg-slate-100'}`}
            >
              <span className="truncate text-sm font-medium text-slate-900">{chat.title}</span>
              <span className="truncate text-xs text-slate-500">{formatDateTime(chat.updated_at)}</span>
            </button>
          )}
        />
      </div>
    </section>
  );
}
