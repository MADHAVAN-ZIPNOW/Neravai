import { usePaging } from '../../../hooks/use-paging';
import { Button } from '../../../ui/button';
import { PagerBar } from '../../../ui/pager';
import { EMPTY_CHILD, EMPTY_DOCUMENT } from '../lib/field-values';
import type { ChildRow, DocumentRow } from '../types';

const ROWS_PER_PAGE = 3;
const INPUT = 'min-h-11 min-w-0 rounded-md border border-slate-300 px-2 text-sm';

interface RowsProps<T> {
  rows: T[];
  onChange: (rows: T[]) => void;
}

function Shell<T>({ rows, onChange, empty, render }: RowsProps<T> & { empty: T; render: (row: T, update: (patch: Partial<T>) => void) => React.ReactNode }) {
  const paging = usePaging(rows.length, ROWS_PER_PAGE);
  const visible = rows.slice(paging.start, paging.start + ROWS_PER_PAGE);
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="min-h-0 flex-1 space-y-2 overflow-hidden">
        {visible.map((row, offset) => {
          const index = paging.start + offset;
          const update = (patch: Partial<T>) => onChange(rows.map((r, i) => (i === index ? { ...r, ...patch } : r)));
          return (
            <div key={index} className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-2">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{render(row, update)}</div>
              <Button variant="secondary" aria-label={`Remove row ${index + 1}`} onClick={() => onChange(rows.filter((_, i) => i !== index))}>
                ✕
              </Button>
            </div>
          );
        })}
        {rows.length === 0 && <p className="text-sm text-slate-600">No rows yet.</p>}
      </div>
      <div className="flex shrink-0 items-center justify-between gap-2">
        <Button variant="secondary" onClick={() => onChange([...rows, empty])}>
          + Add row
        </Button>
        {paging.pageCount > 1 && <PagerBar page={paging.page} pageCount={paging.pageCount} label="Rows" onChange={paging.setPage} />}
      </div>
    </div>
  );
}

export function ChildrenEditor({ rows, onChange }: RowsProps<ChildRow>) {
  return (
    <Shell
      rows={rows}
      onChange={onChange}
      empty={EMPTY_CHILD}
      render={(row, update) => (
        <>
          <input className={INPUT} aria-label="Child name" placeholder="Name" value={row.name} onChange={(e) => update({ name: e.target.value })} />
          <input className={INPUT} type="date" aria-label="Date of birth" value={row.date_of_birth} onChange={(e) => update({ date_of_birth: e.target.value })} />
          <select className={INPUT} aria-label="Gender" value={row.gender} onChange={(e) => update({ gender: e.target.value })}>
            <option value="">Gender</option>
            <option value="male">Male · ஆண்</option>
            <option value="female">Female · பெண்</option>
          </select>
        </>
      )}
    />
  );
}

export function DocumentsEditor({ rows, onChange }: RowsProps<DocumentRow>) {
  const withNumbers = (next: DocumentRow[]) => onChange(next.map((row, index) => ({ ...row, serial_number: index + 1 })));
  return (
    <Shell
      rows={rows}
      onChange={withNumbers}
      empty={{ ...EMPTY_DOCUMENT, serial_number: rows.length + 1 }}
      render={(row, update) => (
        <>
          <input className={INPUT} aria-label="Document name" placeholder="Document" value={row.document_name} onChange={(e) => update({ document_name: e.target.value })} />
          <input className={INPUT} type="date" aria-label="Document date" value={row.document_date ?? ''} onChange={(e) => update({ document_date: e.target.value || null })} />
          <select className={INPUT} aria-label="Original or copy" value={row.document_type} onChange={(e) => update({ document_type: e.target.value })}>
            <option value="original">Original · அசல்</option>
            <option value="photocopy">Copy · நகல்</option>
            <option value="certified_copy">Certified copy</option>
          </select>
          <span className="flex min-h-11 items-center text-sm text-slate-600">No. {row.serial_number}</span>
        </>
      )}
    />
  );
}
