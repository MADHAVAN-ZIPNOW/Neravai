import { useState } from 'react';
import { Link } from 'react-router-dom';
import { formatPercent } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView } from '../../../ui/view-states';
import { usePageReview, type ReviewTarget } from '../hooks/use-page-review';
import type { OcrPage, ReocrDpi } from '../services/ingestion-types';
import { ReasonCell } from './reason-cell';

const DPI_OPTIONS: ReocrDpi[] = [400, 600];

export function confirmCopy(target: ReviewTarget): { title: string; message: string; label: string; danger: boolean } {
  const where = `page ${target.page} of "${target.fileName}"`;
  if (target.action === 'approve') {
    return { title: 'Approve & index page?', message: `${where} will be included in the chunks and indexed. A new job starts.`, label: 'Approve & Index', danger: false };
  }
  if (target.action === 'reject') {
    return { title: 'Reject page?', message: `${where} will be excluded from the chunks. A new job starts.`, label: 'Reject', danger: true };
  }
  return { title: 'Re-run OCR?', message: `${where} will be re-OCR'd at ${target.dpi} dpi. A new job starts.`, label: 'Re-OCR', danger: false };
}

export function ReviewActions({ page, disabled, onAction }: { page: OcrPage; disabled: boolean; onAction: (target: ReviewTarget) => void }) {
  const [dpi, setDpi] = useState<ReocrDpi>(400);
  const base = { documentId: page.document_id, page: page.page_number, fileName: page.file_name };
  const selectId = `dpi-${page.document_id}-${page.page_number}`;

  return (
    <div className="flex items-center gap-2">
      <Button disabled={disabled} onClick={() => onAction({ ...base, action: 'approve' })}>
        Approve & Index
      </Button>
      <Button variant="secondary" disabled={disabled} onClick={() => onAction({ ...base, action: 'reject' })}>
        Reject
      </Button>
      <label className="sr-only" htmlFor={selectId}>
        Re-OCR resolution
      </label>
      <select
        id={selectId}
        value={dpi}
        onChange={(event) => setDpi(Number(event.target.value) as ReocrDpi)}
        className="min-h-11 rounded-md border border-slate-300 bg-white px-2 text-sm"
      >
        {DPI_OPTIONS.map((option) => (
          <option key={option} value={option}>
            {option} dpi
          </option>
        ))}
      </select>
      <Button variant="secondary" disabled={disabled} onClick={() => onAction({ ...base, action: 'reocr', dpi })}>
        Re-OCR
      </Button>
    </div>
  );
}

function buildColumns(isAdmin: boolean, busy: boolean, onAction: (target: ReviewTarget) => void): Column<OcrPage>[] {
  const columns: Column<OcrPage>[] = [
    {
      header: 'Document',
      cell: (page) => (
        <Link to={`/documents/${page.document_id}`} title={page.file_name} className="font-medium text-blue-700 underline">
          {page.file_name}
        </Link>
      ),
      clamp: true,
      width: 'w-56',
    },
    { header: 'Page', cell: (page) => page.page_number },
    { header: 'Confidence', cell: (page) => formatPercent(page.ocr_confidence) },
    { header: 'Why held, and what to do', cell: (page) => <ReasonCell reason={page.review_reason} />, width: 'w-96' },
    { header: 'Table', cell: (page) => (page.table_status === 'TABLE_NEEDS_REVIEW' ? <StatusBadge status={page.table_status} /> : (page.table_status ?? '—')) },
  ];
  if (isAdmin) {
    columns.push({ header: 'Decision', cell: (page) => <ReviewActions page={page} disabled={busy} onAction={onAction} /> });
  }
  return columns;
}

export function ReviewQueue({ pages, isAdmin }: { pages: OcrPage[]; isAdmin: boolean }) {
  const review = usePageReview();
  const copy = review.pending ? confirmCopy(review.pending) : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {review.error && (
        <p role="alert" className="mb-2 flex shrink-0 items-center justify-between gap-2 rounded-md border border-red-200 bg-red-50 px-3 text-sm text-red-800">
          <span className="line-clamp-2 break-words py-1" title={review.error}>
            {review.error}
          </span>
          <button type="button" onClick={review.dismissError} className="min-h-11 shrink-0 font-medium underline">
            Dismiss
          </button>
        </p>
      )}
      {!isAdmin && pages.length > 0 && <p className="mb-2 shrink-0 text-sm text-slate-600">Review actions need the admin role.</p>}
      <div className="min-h-0 flex-1">
        <PagedTable
          label="Review queue"
          columns={buildColumns(isAdmin, review.busy, review.request)}
          rows={pages}
          rowKey={(page) => `${page.document_id}-${page.page_number}`}
          empty={<EmptyView title="Nothing waiting for review" hint="Low-confidence OCR pages and uncertain tables appear here." />}
        />
      </div>
      {review.pending && copy && (
        <ConfirmDialog
          title={copy.title}
          message={copy.message}
          confirmLabel={copy.label}
          confirmVariant={copy.danger ? 'danger' : 'primary'}
          busy={review.busy}
          onConfirm={review.confirm}
          onCancel={review.cancel}
        />
      )}
    </div>
  );
}
