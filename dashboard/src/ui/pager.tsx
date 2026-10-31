import { formatNumber } from '../lib/format';
import { Button } from './button';

interface PagerBarProps {
  page: number;
  pageCount: number;
  total?: number;
  onChange: (page: number) => void;
}

/** Fixed-height pager ("Page 2 of 5") that replaces scrolling everywhere. */
export function PagerBar({ page, pageCount, total, onChange }: PagerBarProps) {
  return (
    <div className="flex h-12 shrink-0 items-center justify-between gap-2 text-sm text-slate-600">
      <span aria-live="polite">
        {total !== undefined && `${formatNumber(total)} total · `}Page {page} of {pageCount}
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
