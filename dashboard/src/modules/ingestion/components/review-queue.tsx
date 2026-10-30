import { useState } from 'react';
import { Link } from 'react-router-dom';
import { formatPercent } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView } from '../../../ui/view-states';
import { usePageReview, type ReviewTarget } from '../hooks/use-page-review';
import type { OcrPage, ReocrDpi } from '../services/ingestion-types';

const DPI_OPTIONS: ReocrDpi[] = [400, 600];

function confirmCopy(target: ReviewTarget): { title: string; message: string; label: string; danger: boolean } {
  const where = `page ${target.page} of "${target.fileName}"`;
  if (target.action === 'approve') {
    return { title: 'Approve & index page?', message: `${where} will be included in the chunks and indexed. A new job starts.`, label: 'Approve & Index', danger: false };
  }
  if (target.action === 'reject') {
    return { title: 'Reject page?', message: `${where} will be excluded from the chunks. A new job starts.`, label: 'Reject', danger: true };
  }
  return { title: 'Re-run OCR?', message: `${where} will be re-OCR'd at ${target.dpi} dpi. A new job starts.`, label: 'Re-OCR', danger: false };
}

interface RowProps {
  page: OcrPage;
  disabled: boolean;
  onAction: (target: ReviewTarget) => void;
}

function ReviewRow({ page, disabled, onAction }: RowProps) {
  const [dpi, setDpi] = useState<ReocrDpi>(400);
  const base = { documentId: page.document_id, page: page.page_number, fileName: page.file_name };

  return (
    <tr>
      <Td className="max-w-xs break-words">
        <Link to={`/documents/${page.document_id}`} className="font-medium text-blue-700 underline">
          {page.file_name}
        </Link>
      </Td>
      <Td>{page.page_number}</Td>
      <Td>{formatPercent(page.ocr_confidence)}</Td>
      <Td className="max-w-xs break-words">{page.review_reason ?? '—'}</Td>
      <Td>{page.table_status === 'TABLE_NEEDS_REVIEW' ? <StatusBadge status={page.table_status} /> : (page.table_status ?? '—')}</Td>
      <Td>
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={disabled} onClick={() => onAction({ ...base, action: 'approve' })}>
            Approve & Index
          </Button>
          <Button variant="secondary" disabled={disabled} onClick={() => onAction({ ...base, action: 'reject' })}>
            Reject
          </Button>
          <label className="sr-only" htmlFor={`dpi-${page.document_id}-${page.page_number}`}>
            Re-OCR resolution
          </label>
          <select
            id={`dpi-${page.document_id}-${page.page_number}`}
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
      </Td>
    </tr>
  );
}

export function ReviewQueue({ pages, isAdmin }: { pages: OcrPage[]; isAdmin: boolean }) {
  const review = usePageReview();
  const copy = review.pending ? confirmCopy(review.pending) : null;

  return (
    <Card title={`Review queue (${pages.length})`} className="mt-6">
      {review.error && (
        <p role="alert" className="mb-4 break-words rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {review.error}{' '}
          <button type="button" onClick={review.dismissError} className="min-h-11 font-medium underline">
            Dismiss
          </button>
        </p>
      )}
      {!isAdmin && pages.length > 0 && <p className="mb-4 text-sm text-slate-600">Review actions need the admin role.</p>}
      {pages.length === 0 ? (
        <EmptyView title="Nothing waiting for review" hint="Low-confidence OCR pages and uncertain tables appear here." />
      ) : (
        <Table label="Review queue">
          <thead>
            <tr>
              <Th>Document</Th>
              <Th>Page</Th>
              <Th>Confidence</Th>
              <Th>Reason</Th>
              <Th>Table</Th>
              <Th>{isAdmin ? 'Decision' : ''}</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {pages.map((page) =>
              isAdmin ? (
                <ReviewRow key={`${page.document_id}-${page.page_number}`} page={page} disabled={review.busy} onAction={review.request} />
              ) : (
                <tr key={`${page.document_id}-${page.page_number}`}>
                  <Td className="max-w-xs break-words">
                    <Link to={`/documents/${page.document_id}`} className="font-medium text-blue-700 underline">
                      {page.file_name}
                    </Link>
                  </Td>
                  <Td>{page.page_number}</Td>
                  <Td>{formatPercent(page.ocr_confidence)}</Td>
                  <Td className="max-w-xs break-words">{page.review_reason ?? '—'}</Td>
                  <Td>{page.table_status === 'TABLE_NEEDS_REVIEW' ? <StatusBadge status={page.table_status} /> : (page.table_status ?? '—')}</Td>
                  <Td />
                </tr>
              ),
            )}
          </tbody>
        </Table>
      )}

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
    </Card>
  );
}
