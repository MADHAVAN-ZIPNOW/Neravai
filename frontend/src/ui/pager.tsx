import { formatNumber } from '../lib/format';
import { Button } from './button';

interface PagerBarProps {
  page: number;
  pageCount: number;
  total?: number;
  /** Word before the numbers, e.g. "Document page" (default "Page"). */
  label?: string;
  onChange: (page: number) => void;
}

/** Fixed-height pager ("Page 2 of 5") that replaces scrolling everywhere. */
export function PagerBar({ page, pageCount, total, label = 'Page', onChange }: PagerBarProps) {
  return (
    <div className="flex h-12 shrink-0 items-center justify-between gap-2 text-sm text-slate-600">
      <span aria-live="polite">
        {total !== undefined && `${formatNumber(total)} total · `}{label} {page} of {pageCount}
      </span>
      <div className="flex gap-2">
        <Button variant="secondary" disabled={page <= 1} onClick={() => onChange(page - 1)} aria-label="Previous page">
          Prev
        </Button>
        <Button variant="secondary" disabled={page >= pageCount} onClick={() => onChange(page + 1)} aria-label="Next page">
          Next
        </Button>
      </div>
    </div>
  );
}

/** Slim pager for narrow Fluent panels (chat history, template list): "‹ 1 / 3 ›", hidden when everything fits on one page. */
export function CompactPager({ page, pageCount, onChange }: { page: number; pageCount: number; onChange: (page: number) => void }) {
  if (pageCount <= 1) return null;
  const arrow = 'flex h-7 w-7 items-center justify-center rounded-md text-[#323130] hover:bg-[#edebe9] disabled:text-[#c8c6c4] disabled:hover:bg-transparent';
  return (
    <div className="flex h-9 shrink-0 items-center justify-center gap-2 text-xs text-[#605e5c]">
      <button type="button" className={arrow} disabled={page <= 1} onClick={() => onChange(page - 1)} aria-label="Previous page">‹</button>
      <span aria-live="polite">{page} / {pageCount}</span>
      <button type="button" className={arrow} disabled={page >= pageCount} onClick={() => onChange(page + 1)} aria-label="Next page">›</button>
    </div>
  );
}
