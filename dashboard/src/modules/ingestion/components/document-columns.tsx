import { Link } from 'react-router-dom';
import { formatDateTime, formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import type { Column } from '../../../ui/paged-table';
import { StatusBadge } from '../../../ui/status-badge';
import type { ActionTarget } from '../hooks/use-document-actions';
import type { DocumentRow } from '../services/ingestion-types';

interface DocumentColumnOptions {
  isAdmin: boolean;
  busy: boolean;
  onAction: (target: ActionTarget) => void;
}

export function buildDocumentColumns({ isAdmin, busy, onAction }: DocumentColumnOptions): Column<DocumentRow>[] {
  return [
    {
      header: 'File',
      cell: (doc) => (
        <span title={doc.file_name}>
          <span className="font-medium">{doc.file_name}</span>
          {doc.matter_name && <span className="block text-xs text-slate-600">{doc.matter_name}</span>}
        </span>
      ),
      clamp: true,
      width: 'w-60',
    },
    { header: 'Version', cell: (doc) => (doc.version_number === null ? '—' : `v${doc.version_number}`) },
    { header: 'Status', cell: (doc) => <StatusBadge status={doc.job_status ?? doc.version_status} /> },
    { header: 'Pages', cell: (doc) => formatNumber(doc.page_count) },
    { header: 'Chunks', cell: (doc) => formatNumber(doc.chunk_count) },
    { header: 'Embeddings', cell: (doc) => formatNumber(doc.embedding_count) },
    { header: 'Uploaded', cell: (doc) => formatDateTime(doc.created_at), className: 'whitespace-nowrap' },
    { header: 'Completed', cell: (doc) => formatDateTime(doc.completed_at), className: 'whitespace-nowrap' },
    {
      header: 'Actions',
      cell: (doc) => (
        <div className="flex gap-2">
          <Link
            to={`/documents/${doc.id}`}
            className="inline-flex min-h-11 items-center rounded-md border border-slate-300 px-3 text-sm font-medium hover:bg-slate-100"
          >
            View
          </Link>
          {isAdmin && (
            <>
              <Button
                variant="secondary"
                disabled={doc.job_id === null || busy}
                onClick={() => doc.job_id !== null && onAction({ action: 'retry', id: doc.job_id, fileName: doc.file_name })}
              >
                Retry
              </Button>
              <Button variant="secondary" disabled={busy} onClick={() => onAction({ action: 'reprocess', id: doc.id, fileName: doc.file_name })}>
                Reprocess
              </Button>
              <Button variant="danger" disabled={busy} onClick={() => onAction({ action: 'delete', id: doc.id, fileName: doc.file_name })}>
                Delete
              </Button>
            </>
          )}
        </div>
      ),
    },
  ];
}
