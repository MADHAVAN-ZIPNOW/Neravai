import { useEffect, useState } from 'react';
import { useElementSize } from '../../../hooks/use-element-size';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatLabel } from '../../../lib/format';
import { fitCount, ROW_HEIGHT, SCROLLBAR_ALLOWANCE, TABLE_HEAD_HEIGHT } from '../../../lib/layout';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PageHeader } from '../../../ui/page-header';
import { PagerBar } from '../../../ui/pager';
import { TableView } from '../../../ui/paged-table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { buildDocumentColumns } from '../components/document-columns';
import { useRowActions } from '../hooks/use-document-actions';
import { ingestionApi } from '../services/ingestion-api';
import type { DocumentRow, Paged } from '../services/ingestion-types';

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

async function loadPage(query: string, status: string, pageSize: number, page: number): Promise<Paged<DocumentRow> | null> {
  if (pageSize === 0) return null;
  return ingestionApi.documents({ q: query, status, limit: pageSize, offset: (page - 1) * pageSize });
}

export function DocumentsPage() {
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const area = useElementSize<HTMLDivElement>();
  const pageSize = fitCount(area.height, ROW_HEIGHT, TABLE_HEAD_HEIGHT + SCROLLBAR_ALLOWANCE);
  const { isAdmin } = useRole();

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const documents = useLiveData(() => loadPage(query, status, pageSize, page), [query, status, page, pageSize]);
  const actions = useRowActions(documents.reload);
  const total = documents.data?.total ?? 0;
  const pageCount = pageSize > 0 ? Math.max(1, Math.ceil(total / pageSize)) : 1;

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  const columns = buildDocumentColumns({ isAdmin, busy: actions.busy, onAction: actions.request });
  const confirmText = actions.pending && actions.pending.action !== 'retry' ? CONFIRM_TEXT[actions.pending.action] : null;
  const inputClass = 'min-h-11 rounded-md border border-slate-300 bg-white px-3 text-sm';
  const items = documents.data?.items ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Documents" subtitle="Every file the pipeline has seen, with its current state." />
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />
      <Card fill>
        <div className="flex h-full min-h-0 flex-col">
          <div className="mb-3 flex shrink-0 flex-wrap items-end gap-3">
            <label className="flex min-w-48 flex-1 flex-col text-sm font-medium text-slate-800">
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
                  setPage(1);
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

          <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden">
            {(pageSize === 0 || (documents.loading && !documents.data)) && <LoadingView />}
            {documents.error && !documents.data && <ErrorView message={documents.error} onRetry={documents.reload} />}
            {documents.data && items.length === 0 && <EmptyView title="No documents found" hint="Change the filters, or drop files into the incoming folder." />}
            {documents.data && items.length > 0 && (
              <TableView label="Documents" columns={columns} rows={items} rowKey={(doc) => `${doc.id}-${doc.version_id}`} />
            )}
          </div>
          <PagerBar page={Math.min(page, pageCount)} pageCount={pageCount} total={total} onChange={setPage} />
        </div>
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
    </div>
  );
}
