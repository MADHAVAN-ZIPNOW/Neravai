import { useState } from 'react';

/** Client-side paging; the page index is clamped when the page count shrinks (e.g. after a resize). */
export function usePaging(totalItems: number, pageSize: number) {
  const [page, setPage] = useState(1);
  const pageCount = pageSize > 0 ? Math.max(1, Math.ceil(totalItems / pageSize)) : 1;
  const current = Math.min(page, pageCount);
  return { page: current, setPage, pageCount, start: (current - 1) * pageSize };
}
