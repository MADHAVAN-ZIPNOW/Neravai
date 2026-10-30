import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatDateTime, formatLabel, formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PageHeader } from '../../../ui/page-header';
import { Pager } from '../../../ui/pager';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { useRowActions } from '../hooks/use-document-actions';
import { ingestionApi } from '../services/ingestion-api';

const PAGE_SIZE = 25;
const STATUS_FILTERS = [
  'COMPLETED',
  'COMPLETED_WITH_WARNINGS',
  'QUEUED',
  'EXTRACTING',
  'OCR_RUNNING',
  'OCR_REVIEW',
  'CLEANING',
  'LAYOUT_PROCESSING',
  'STRUCTURING',
  'CHUNKING',
  'EMBEDDING',
  'INDEXING',
  'ACCEPTANCE_TESTING',
  'FAILED',
  'DEAD_LETTER',
  'SUPERSEDED',
  'ARCHIVED',
];

const CONFIRM_TEXT = {
  reprocess: { title: 'Reprocess document?', label: 'Reprocess', body: 'will be run through the whole pipeline again.' },
  delete: { title: 'Delete document?', label: 'Delete', body: 'and all its pages, chunks and vectors will be removed. The original file is kept for audit.' },
} as const;

export function DocumentsPage() {
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim());
      setOffset(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const documents = useLiveData(
    () => ingestionApi.documents({ q: query, status, limit: PAGE_SIZE, offset }),
    [query, status, offset],
  );
  const actions = useRowActions(documents.reload);
  const { isAdmin } = useRole();
  const confirmText = actions.pending && actions.pending.action !== 'retry' ? CONFIRM_TEXT[actions.pending.action] : null;
  const inputClass = 'min-h-11 rounded-md border border-slate-300 bg-white px-3 text-sm';

  return (
    <>
      <PageHeader title="Documents" subtitle="Every file the pipeline has seen, with its current state." />
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />

      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <label className="flex min-w-0 flex-1 flex-col text-sm font-medium text-slate-800">
            Search file name
            <input className={`${inputClass} mt-1`} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="e.g. notice" />
          </label>
          <label className="flex flex-col text-sm font-medium text-slate-800">
            Status
            <select
              className={`${inputClass} mt-1`}
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All statuses</option>
              {STATUS_FILTERS.map((option) => (
                <option key={option} value={option}>
                  {formatLabel(option)}
                </option>
              ))}
            </select>
          </label>
        </div>

        {documents.loading && !documents.data && <LoadingView />}
        {documents.error && !documents.data && <ErrorView message={documents.error} onRetry={documents.reload} />}
        {documents.data && documents.data.items.length === 0 && (
          <EmptyView title="No documents found" hint="Change the filters, or drop files into the incoming folder." />
        )}
        {documents.data && documents.data.items.length > 0 && (
          <>
            <Table label="Documents">
              <thead>
                <tr>
                  <Th>File</Th>
                  <Th>Version</Th>
                  <Th>Status</Th>
                  <Th>Pages</Th>
                  <Th>Chunks</Th>
                  <Th>Embeddings</Th>
                  <Th>Uploaded</Th>
                  <Th>Completed</Th>
                  <Th>Actions</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {documents.data.items.map((doc) => (
                  <tr key={`${doc.id}-${doc.version_id}`}>
                    <Td className="max-w-xs break-words">
                      <span className="font-medium">{doc.file_name}</span>
                      {doc.matter_name && <span className="block text-xs text-slate-600">{doc.matter_name}</span>}
                    </Td>
                    <Td>{doc.version_number === null ? '—' : `v${doc.version_number}`}</Td>
                    <Td>
                      <StatusBadge status={doc.job_status ?? doc.version_status} />
                    </Td>
                    <Td>{formatNumber(doc.page_count)}</Td>
                    <Td>{formatNumber(doc.chunk_count)}</Td>
                    <Td>{formatNumber(doc.embedding_count)}</Td>
                    <Td className="whitespace-nowrap">{formatDateTime(doc.created_at)}</Td>
                    <Td className="whitespace-nowrap">{formatDateTime(doc.completed_at)}</Td>
                    <Td>
                      <div className="flex flex-wrap gap-2">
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
                              disabled={doc.job_id === null || actions.busy}
                              onClick={() => doc.job_id !== null && actions.request({ action: 'retry', id: doc.job_id, fileName: doc.file_name })}
                            >
                              Retry
                            </Button>
                            <Button variant="secondary" disabled={actions.busy} onClick={() => actions.request({ action: 'reprocess', id: doc.id, fileName: doc.file_name })}>
                              Reprocess
                            </Button>
                            <Button variant="danger" disabled={actions.busy} onClick={() => actions.request({ action: 'delete', id: doc.id, fileName: doc.file_name })}>
                              Delete
                            </Button>
                          </>
                        )}
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager offset={offset} limit={PAGE_SIZE} total={documents.data.total} onChange={setOffset} />
          </>
        )}
      </Card>

      {actions.pending && confirmText && (
        <ConfirmDialog
          title={confirmText.title}
          message={`"${actions.pending.fileName}" ${confirmText.body}`}
          confirmLabel={confirmText.label}
          busy={actions.busy}
          onConfirm={actions.confirm}
          onCancel={actions.cancel}
        />
      )}
    </>
  );
}
