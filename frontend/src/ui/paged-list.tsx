import type { ReactNode } from 'react';
import { useElementSize } from '../hooks/use-element-size';
import { usePaging } from '../hooks/use-paging';
import { fitCount } from '../lib/layout';
import { CompactPager, PagerBar } from './pager';

interface PagedListProps<T> {
  items: T[];
  /** Every row is exactly this tall (px), so the fitted count is exact. */
  itemHeight: number;
  rowKey: (item: T) => string | number;
  renderItem: (item: T) => ReactNode;
  empty: ReactNode;
  /** Slim pager, hidden on one page (for narrow Fluent panels). */
  compact?: boolean;
}

/** Fills its parent with as many fixed-height rows as fit; the rest via Prev/Next. */
export function PagedList<T>({ items, itemHeight, rowKey, renderItem, empty, compact = false }: PagedListProps<T>) {
  const area = useElementSize<HTMLDivElement>();
  const pageSize = fitCount(area.height, itemHeight);
  const paging = usePaging(items.length, pageSize);
  const visible = items.slice(paging.start, paging.start + pageSize);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden">
        {items.length === 0 ? (
          empty
        ) : (
          <ul>
            {visible.map((item) => (
              <li key={rowKey(item)} style={{ height: itemHeight }} className={`overflow-hidden ${compact ? 'py-0.5' : 'border-b border-slate-100'}`}>
                {renderItem(item)}
              </li>
            ))}
          </ul>
        )}
      </div>
      {compact ? (
        <CompactPager page={paging.page} pageCount={paging.pageCount} onChange={paging.setPage} />
      ) : (
        <PagerBar page={paging.page} pageCount={paging.pageCount} total={items.length} onChange={paging.setPage} />
      )}
    </div>
  );
}
