import { useEffect, useRef, useState, type ReactNode } from 'react';
import { text } from '../../ask/labels';
import { CHAT } from '../chat-labels';
import { H } from '../history-labels';
import { HistoryPanel, type HistoryPanelProps } from './history-panel';
import { CloseIcon, PlusIcon, RailIcon, SearchIcon } from './history-icons';

const STORE = 'chat-rail-open';

function startOpen(): boolean {
  try {
    return localStorage.getItem(STORE) !== 'closed';
  } catch {
    return true;
  }
}

/**
 * The chat history rail beside the conversation (large screens; small screens use HistoryDrawer): New chat, Search, Pinned and Recent
 * conversations, collapsible to an icon strip. The open/closed state is a screen preference only, never history.
 */
export function HistoryRail({ busy, onNew, ...panel }: HistoryPanelProps & { busy: boolean; onNew: () => void }) {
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
  const iconButton = 'flex h-9 w-9 items-center justify-center rounded-md text-[#605e5c] hover:bg-[#edebe9]';

  return (
    <aside className={`hidden min-h-0 shrink-0 flex-col border-r border-[#edebe9] bg-[#faf9f8] transition-[width] lg:flex ${open ? 'w-64' : 'w-14'}`}>
      <div className={`flex shrink-0 items-center gap-1 p-2 ${open ? 'justify-between' : 'flex-col'}`}>
        <button type="button" onClick={toggle} aria-label={text(open ? CHAT.collapse : CHAT.expand)} title={text(open ? CHAT.collapse : CHAT.expand)} className={iconButton}>
          <RailIcon />
        </button>
        <button type="button" onClick={onNew} disabled={busy} title={text(CHAT.newChat)}
          className={`flex h-9 items-center justify-center gap-1.5 rounded-md text-sm font-semibold text-[#0078d4] hover:bg-[#eff6fc] disabled:opacity-50 ${open ? 'px-3' : 'w-9'}`}>
          <PlusIcon />
          {open && text(CHAT.newChat).replace('+ ', '')}
        </button>
        {!open && (
          <button type="button" onClick={() => panel.onSearch()} aria-label={text(H.search)} title={text(H.search)} className={iconButton}><SearchIcon /></button>
        )}
      </div>
      {open && <HistoryPanel {...panel} />}
    </aside>
  );
}

/** The chat history on small screens: a panel that slides over the chat from the left (the rail is hidden below the lg breakpoint). */
export function HistoryDrawer({ onClose, onNew, busy, children }: { onClose: () => void; onNew: () => void; busy: boolean; children: ReactNode }) {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeButton.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseRef.current();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <div className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[1px] lg:hidden" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label={text(H.chats)} onClick={(event) => event.stopPropagation()}
        className="flex h-full w-[min(20rem,86vw)] flex-col border-r border-[#e1dfdd] bg-[#faf9f8] shadow-xl">
        <div className="flex shrink-0 items-center justify-between gap-2 p-2">
          <button type="button" onClick={onNew} disabled={busy}
            className="flex h-10 items-center gap-1.5 rounded-md px-3 text-sm font-semibold text-[#0078d4] hover:bg-[#eff6fc] disabled:opacity-50">
            <PlusIcon />
            {text(CHAT.newChat).replace('+ ', '')}
          </button>
          <button ref={closeButton} type="button" onClick={onClose} aria-label={text(H.close)} title={text(H.close)}
            className="flex h-10 w-10 items-center justify-center rounded-md text-[#605e5c] hover:bg-[#edebe9]">
            <CloseIcon />
          </button>
        </div>
        {children}
      </aside>
    </div>
  );
}
