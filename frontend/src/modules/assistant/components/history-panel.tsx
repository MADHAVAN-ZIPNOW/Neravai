import { PagedList } from '../../../ui/paged-list';
import { Spinner } from '../../../ui/view-states';
import { text } from '../../ask/labels';
import { H } from '../history-labels';
import type { ConversationSummary, KindFilter } from '../history-types';
import { displayTitle, when } from '../lib/history-format';
import { ConversationMenu, type ConversationAction } from './conversation-menu';
import { PinIcon, SearchIcon } from './history-icons';

const ROW_HEIGHT = 48;
/** How many pinned conversations the sidebar lists; the rest are one click away in Search, filtered to Pinned. */
const PINNED_SHOWN = 4;

export interface HistoryPanelProps {
  items: ConversationSummary[];
  activeKey: string | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onSelect: (item: ConversationSummary) => void;
  onSearch: (filter?: KindFilter) => void;
  onAction: (item: ConversationSummary, action: ConversationAction) => void;
}

function Row({ item, active, onSelect, onAction }: {
  item: ConversationSummary; active: boolean; onSelect: () => void; onAction: (action: ConversationAction) => void;
}) {
  const title = displayTitle(item.title);
  return (
    <div className="group relative h-full">
      <button type="button" onClick={onSelect} aria-current={active ? 'true' : undefined} title={title}
        className={`flex h-full w-full flex-col justify-center overflow-hidden rounded-md pl-3 pr-9 text-left transition ${active ? 'bg-white shadow-[0_1px_2px_rgba(0,0,0,0.08)] ring-1 ring-inset ring-[#e1dfdd]' : 'hover:bg-[#edebe9]'}`}>
        <span className={`truncate text-[13px] capitalize ${active ? 'font-semibold text-[#201f1e]' : 'text-[#323130]'}`}>{title}</span>
        <span className="truncate text-[11px] text-[#a19f9d]">{when(item.updatedAt)}</span>
      </button>
      <div className="absolute right-1 top-1/2 -translate-y-1/2">
        <ConversationMenu pinned={item.pinned} label={title} onAction={onAction} forceVisible={active} />
      </div>
    </div>
  );
}

/**
 * The sidebar's content, shared by the desktop rail and the mobile drawer: Search, then Pinned, then Recent (newest activity first).
 * Recent pages with the same Prev/Next as the rest of the app, so nothing scrolls.
 */
export function HistoryPanel({ items, activeKey, loading, error, onRetry, onSelect, onSearch, onAction }: HistoryPanelProps) {
  const pinned = items.filter((item) => item.pinned);
  const recent = items.filter((item) => !item.pinned);
  const shown = pinned.slice(0, PINNED_SHOWN);
  const row = (item: ConversationSummary) => (
    <Row item={item} active={item.id === activeKey} onSelect={() => onSelect(item)} onAction={(action) => onAction(item, action)} />
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col px-2 pb-2">
      <button type="button" onClick={() => onSearch()}
        className="mb-2 flex h-9 w-full shrink-0 items-center gap-2 rounded-md border border-[#e1dfdd] bg-white px-3 text-left text-sm text-[#605e5c] hover:border-[#c8c6c4]">
        <SearchIcon />
        {text(H.search)}
      </button>

      {loading ? (
        <div className="flex flex-1 items-start justify-center pt-6" role="status" aria-label="Loading"><Spinner size={22} /></div>
      ) : error ? (
        <div className="px-2 text-xs text-[#a4262c]" role="alert">
          <p>{text(H.loadFailed)}</p>
          <button type="button" onClick={onRetry} className="mt-1 font-semibold underline">{text(H.retry)}</button>
        </div>
      ) : (
        <>
          {shown.length > 0 && (
            <section aria-label={text(H.pinned)} className="shrink-0">
              <p className="mb-1 flex items-center gap-1 px-2 text-[11px] font-semibold uppercase tracking-wide text-[#a19f9d]"><PinIcon size={12} />{text(H.pinned)}</p>
              <ul>
                {shown.map((item) => <li key={item.id} style={{ height: ROW_HEIGHT }} className="py-0.5">{row(item)}</li>)}
              </ul>
              {pinned.length > shown.length && (
                <button type="button" onClick={() => onSearch('pinned')} className="px-2 pb-1 text-xs font-semibold text-[#0f6cbd] hover:underline">
                  +{pinned.length - shown.length} {text(H.morePinned)}
                </button>
              )}
            </section>
          )}
          <p className="mb-1 mt-2 shrink-0 px-2 text-[11px] font-semibold uppercase tracking-wide text-[#a19f9d]">{text(H.recent)}</p>
          <div className="min-h-0 flex-1">
            <PagedList
              items={recent}
              itemHeight={ROW_HEIGHT}
              rowKey={(item) => item.id}
              compact
              empty={items.length === 0 ? <p className="px-2 text-xs text-[#605e5c]">{text(H.noHistory)}</p> : null}
              renderItem={row}
            />
          </div>
        </>
      )}
    </div>
  );
}
