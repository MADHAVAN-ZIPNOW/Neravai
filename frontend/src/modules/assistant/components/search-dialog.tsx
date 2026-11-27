import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { useElementSize } from '../../../hooks/use-element-size';
import { fitCount } from '../../../lib/layout';
import { CompactPager } from '../../../ui/pager';
import { ErrorView, Spinner } from '../../../ui/view-states';
import { text, type Label } from '../../ask/labels';
import { FILTERS, H, KIND_LABEL } from '../history-labels';
import type { ConversationSummary, HistoryPage, KindFilter, MatchedIn } from '../history-types';
import { displayTitle, when } from '../lib/history-format';
import { historyApi } from '../services/history-api';
import { CloseIcon, SearchIcon } from './history-icons';

/** The words of a search, lower-cased. */
const searchTerms = (query: string): string[] => query.toLowerCase().split(/\s+/).filter(Boolean);

const escapeRegExp = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Splits `text` into pieces, marking the ones that match a search term (for <mark>). */
function highlightParts(text: string, terms: string[]): { text: string; hit: boolean }[] {
  if (terms.length === 0 || !text) return [{ text, hit: false }];
  // split with one capturing group: the odd pieces are the matches
  const pieces = text.split(new RegExp(`(${terms.map(escapeRegExp).join('|')})`, 'gi'));
  return pieces.map((piece, index) => ({ text: piece, hit: index % 2 === 1 })).filter((part) => part.text !== '');
}

const ROW_HEIGHT = 76;
const DEBOUNCE_MS = 250;
const MATCH_LABEL: Record<MatchedIn, Label> = { title: H.matchedTitle, question: H.matchedQuestion, answer: H.matchedAnswer };

function Marked({ value, terms }: { value: string; terms: string[] }) {
  return <>{highlightParts(value, terms).map((part, index) => (part.hit ? <mark key={index} className="rounded-sm bg-[#fff4ce] px-0.5 text-inherit">{part.text}</mark> : <span key={index}>{part.text}</span>))}</>;
}

/**
 * ChatGPT-style search over the conversation history. Text, the kind chips and the date range always work together: each result must pass all
 * of them. Results are fetched a page at a time (offset/limit) from the server.
 */
export function SearchDialog({ initialFilter = 'all', onOpen, onClose }: { initialFilter?: KindFilter; onOpen: (item: ConversationSummary) => void; onClose: () => void }) {
  const [query, setQuery] = useState('');
  const [debounced, setDebounced] = useState('');
  const [filter, setFilter] = useState<KindFilter>(initialFilter);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<HistoryPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const area = useElementSize<HTMLDivElement>();
  const pageSize = fitCount(area.height, ROW_HEIGHT);
  const badRange = from !== '' && to !== '' && from > to;
  const terms = searchTerms(debounced);

  useEffect(() => {
    input.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseRef.current();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => setPage(1), [debounced, filter, from, to]);

  useEffect(() => {
    if (pageSize === 0 || badRange) return undefined;
    let current = true; // only the newest request may fill the list
    setLoading(true);
    historyApi.list({ q: debounced, filter, from: from || null, to: to || null, limit: pageSize, offset: (page - 1) * pageSize })
      .then((found) => {
        if (!current) return;
        setResult(found);
        setError(null);
      })
      .catch((caught) => current && setError(errorMessage(caught)))
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [debounced, filter, from, to, page, pageSize, badRange, attempt]);

  const open = useCallback((item: ConversationSummary) => {
    onOpen(item);
    onClose();
  }, [onOpen, onClose]);

  const total = result?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));
  const hasDates = from !== '' || to !== '';
  const dateField = 'h-9 rounded border border-[#d1d1d1] bg-white px-2 text-sm text-[#201f1e] outline-none focus:border-[#0f6cbd] focus:ring-1 focus:ring-[#0f6cbd]';

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 p-3 backdrop-blur-[1px] sm:pt-[6vh]" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={text(H.searchTitle)} onClick={(event) => event.stopPropagation()}
        className="flex h-[min(92vh,680px)] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-[#e1dfdd] bg-white shadow-xl">
        <div className="flex shrink-0 items-center gap-2 border-b border-[#edebe9] px-4">
          <span className="text-[#605e5c]"><SearchIcon /></span>
          <input ref={input} value={query} onChange={(event) => setQuery(event.target.value)} placeholder={text(H.searchPlaceholder)} aria-label={text(H.searchTitle)}
            className="h-12 min-w-0 flex-1 bg-transparent text-[15px] text-[#201f1e] outline-none placeholder:text-[#a19f9d]" />
          {query && (
            <button type="button" onClick={() => { setQuery(''); input.current?.focus(); }} aria-label={text(H.clearSearch)} title={text(H.clearSearch)}
              className="flex h-8 w-8 items-center justify-center rounded-md text-[#605e5c] hover:bg-[#f3f2f1]"><CloseIcon /></button>
          )}
          <button type="button" onClick={onClose} className="h-8 shrink-0 rounded border border-[#d1d1d1] px-3 text-xs font-semibold text-[#242424] hover:bg-[#f5f5f5]">{text(H.close)}</button>
        </div>

        <div className="shrink-0 space-y-2 border-b border-[#edebe9] bg-[#faf9f8] px-4 py-2.5">
          <div role="group" aria-label={text(H.filters)} className="flex flex-wrap gap-1.5">
            {FILTERS.map((item) => (
              <button key={item.id} type="button" aria-pressed={filter === item.id} onClick={() => setFilter(item.id)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${filter === item.id ? 'border-[#0f6cbd] bg-[#0f6cbd] text-white' : 'border-[#d1d1d1] bg-white text-[#323130] hover:bg-[#f3f2f1]'}`}>
                {text(item.label)}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-[#605e5c]">
            <label className="flex items-center gap-1.5">{text(H.from)}
              <input type="date" value={from} max={to || undefined} onChange={(event) => setFrom(event.target.value)} className={dateField} />
            </label>
            <label className="flex items-center gap-1.5">{text(H.to)}
              <input type="date" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} className={dateField} />
            </label>
            {hasDates && <button type="button" onClick={() => { setFrom(''); setTo(''); }} className="font-semibold text-[#0f6cbd] hover:underline">{text(H.clearDates)}</button>}
          </div>
          {badRange && <p role="alert" className="text-xs text-[#a4262c]">{text(H.badRange)}</p>}
        </div>

        <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden px-2 py-1">
          {error ? (
            <ErrorView message={`${text(H.loadFailed)}: ${error}`} onRetry={() => setAttempt((value) => value + 1)} />
          ) : result === null || (loading && result.items.length === 0) ? (
            <div className="flex h-full items-center justify-center" role="status" aria-label="Loading"><Spinner size={26} /></div>
          ) : result.items.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center px-4 text-center">
              <p className="font-medium text-[#323130]">{text(H.noMatches)}</p>
              <p className="mt-1 text-sm text-[#605e5c]">{text(H.noMatchesHint)}</p>
            </div>
          ) : (
            <ul className={loading ? 'opacity-60 transition-opacity' : 'transition-opacity'} aria-busy={loading}>
              {result.items.map((item) => (
                <li key={item.id} style={{ height: ROW_HEIGHT }} className="py-0.5">
                  <button type="button" onClick={() => open(item)}
                    className="flex h-full w-full flex-col justify-center gap-0.5 overflow-hidden rounded-md px-3 text-left hover:bg-[#f3f2f1] focus-visible:bg-[#f3f2f1] focus-visible:outline-none">
                    <span className="truncate text-sm font-semibold capitalize text-[#201f1e]"><Marked value={displayTitle(item.title)} terms={terms} /></span>
                    {item.snippet && (
                      <span className="line-clamp-1 text-xs text-[#424242]">
                        {item.matchedIn && <span className="mr-1.5 rounded bg-[#edebe9] px-1 py-px text-[10px] font-semibold uppercase text-[#605e5c]">{text(MATCH_LABEL[item.matchedIn])}</span>}
                        <Marked value={item.snippet} terms={terms} />
                      </span>
                    )}
                    <span className="flex items-center gap-1.5 truncate text-[11px] text-[#a19f9d]">
                      <span>{when(item.updatedAt)}</span>
                      {item.kinds.map((kind) => <span key={kind} className="rounded-full bg-[#eff6fc] px-1.5 py-px text-[10px] font-semibold text-[#004578]">{text(KIND_LABEL[kind])}</span>)}
                      {item.pinned && <span className="rounded-full bg-[#fff4ce] px-1.5 py-px text-[10px] font-semibold text-[#835b00]">{text(H.pinned)}</span>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="flex shrink-0 items-center justify-between border-t border-[#edebe9] px-4 text-xs text-[#605e5c]">
          <span aria-live="polite">{result && !error ? `${text(H.results)}: ${total}` : ''}</span>
          <CompactPager page={page} pageCount={pageCount} onChange={setPage} />
          {pageCount <= 1 && <span className="h-9" />}
        </div>
      </div>
    </div>
  );
}
