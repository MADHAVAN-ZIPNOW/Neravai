import { formatDateTime } from '../../../lib/format';
import { PagedList } from '../../../ui/paged-list';
import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';
import type { ChatSummary } from '../types';

const ROW_HEIGHT = 52;

/** The user's petition chats inside the chat card (newest first), as many as fit, Prev / Next for the rest. */
export function FluentChatList({ chats, activeId, onSelect }: { chats: ChatSummary[]; activeId: number | null; onSelect: (id: number) => void }) {
  return (
    <nav aria-label={text(CHAT.chats)} className="flex h-full min-h-0 flex-col">
      <p className="mb-1 shrink-0 px-2 text-[11px] font-semibold uppercase tracking-wide text-[#605e5c]">{text(CHAT.chats)} ({chats.length})</p>
      <div className="min-h-0 flex-1">
        <PagedList
          items={chats}
          itemHeight={ROW_HEIGHT}
          rowKey={(chat) => chat.id}
          empty={<p className="px-2 text-xs text-[#605e5c]">{text(CHAT.noChats)}</p>}
          renderItem={(chat) => {
            const active = chat.id === activeId;
            return (
              <button
                type="button"
                onClick={() => onSelect(chat.id)}
                aria-current={active ? 'true' : undefined}
                className={`relative flex h-full w-full flex-col justify-center overflow-hidden rounded-md px-3 text-left transition ${
                  active ? 'bg-[#eff6fc]' : 'hover:bg-[#f3f2f1]'}`}
              >
                {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-[#0078d4]" aria-hidden />}
                <span className={`truncate text-sm ${active ? 'font-semibold text-[#201f1e]' : 'text-[#323130]'}`}>{chat.title}</span>
                <span className="truncate text-[11px] text-[#605e5c]">{formatDateTime(chat.updated_at)}</span>
              </button>
            );
          }}
        />
      </div>
    </nav>
  );
}
