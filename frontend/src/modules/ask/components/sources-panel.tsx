import { usePaging } from '../../../hooks/use-paging';
import { PagerBar } from '../../../ui/pager';
import { LABELS, text } from '../labels';
import type { RagCitation } from '../types';

/** The sources behind an answer, one at a time (Prev / Next, never a scrollbar): where it is, and the exact words quoted from it. */
export function SourcesPanel({ citations }: { citations: RagCitation[] }) {
  const paging = usePaging(citations.length, 1);
  const citation = citations[paging.start];
  const pages = citation && (citation.page_start === citation.page_end ? `${citation.page_start}` : `${citation.page_start}–${citation.page_end}`);

  return (
    <aside className="flex h-full min-h-0 flex-col rounded-xl border border-[#e1dfdd] bg-[#faf9f8] p-4">
      <h3 className="mb-3 text-sm font-semibold text-[#201f1e]">{text(LABELS.sources)} {citations.length > 0 && `(${citations.length})`}</h3>
      {!citation ? (
        <p className="text-sm text-[#605e5c]">{text(LABELS.noSources)}</p>
      ) : (
        <div className="min-h-0 flex-1 space-y-3 overflow-hidden">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded bg-[#0078d4] px-2 py-0.5 font-bold text-white">[{citation.marker}]</span>
            <span className="font-semibold text-[#201f1e]">{text(LABELS.document)} {citation.document_id}</span>
            <span className="text-[#605e5c]">· {text(LABELS.page)} {pages}</span>
            {citation.section && <span className="text-[#605e5c]">· {citation.section}</span>}
          </div>
          {citation.quotes.map((quote) => (
            <blockquote key={quote} className="rounded-r-md border-l-4 border-[#107c10] bg-white px-3 py-2 text-sm leading-6 text-[#201f1e] shadow-sm">
              “{quote}”
            </blockquote>
          ))}
        </div>
      )}
      {citations.length > 1 && (
        <PagerBar page={paging.page} pageCount={paging.pageCount} label={text(LABELS.sources)} onChange={paging.setPage} />
      )}
    </aside>
  );
}
