import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatDateTime, formatNumber, formatPercent } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { Pager } from '../../../ui/pager';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { JobListTable } from '../components/job-list-table';
import { RollbackBadge } from '../components/rollback-badge';
import { ValidationPanel } from '../components/validation-panel';
import { VersionsPanel } from '../components/versions-panel';
import { useRowActions } from '../hooks/use-document-actions';
import { ingestionApi } from '../services/ingestion-api';

type Tab = 'pages' | 'chunks' | 'jobs';
const TABS: { id: Tab; label: string }[] = [
  { id: 'pages', label: 'Pages' },
  { id: 'chunks', label: 'Chunks' },
  { id: 'jobs', label: 'Jobs' },
];
const CHUNK_PAGE_SIZE = 25;

function PagesTab({ id }: { id: number }) {
  const pages = useLiveData(() => ingestionApi.documentPages(id), [id]);
  if (pages.loading && !pages.data) return <LoadingView />;
  if (pages.error && !pages.data) return <ErrorView message={pages.error} onRetry={pages.reload} />;
  if (!pages.data || pages.data.length === 0) return <EmptyView title="No pages extracted yet" />;
  return (
    <Table label="Pages">
      <thead>
        <tr>
          <Th>Page</Th>
          <Th>Method</Th>
          <Th>OCR confidence</Th>
          <Th>OCR status</Th>
          <Th>Review</Th>
          <Th>Layout</Th>
          <Th>Text</Th>
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {pages.data.map((page) => (
          <tr key={page.page_number}>
            <Td>{page.page_number}</Td>
            <Td>{page.extraction_method === 'ocr' ? `OCR${page.ocr_dpi ? ` @ ${page.ocr_dpi} dpi` : ''}` : 'Native text'}</Td>
            <Td>{formatPercent(page.ocr_confidence)}</Td>
            <Td>
              <StatusBadge status={page.ocr_status} />
            </Td>
            <Td className="max-w-xs break-words">
              {page.table_status === 'TABLE_NEEDS_REVIEW' && <StatusBadge status={page.table_status} />}
              {page.review_reason ?? (page.table_status === 'TABLE_NEEDS_REVIEW' ? '' : '—')}
            </Td>
            <Td>{page.layout_type ?? '—'}</Td>
            <Td className="max-w-md break-words text-slate-600">{page.text_preview}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function ChunksTab({ id }: { id: number }) {
  const [offset, setOffset] = useState(0);
  const chunks = useLiveData(() => ingestionApi.documentChunks(id, { limit: CHUNK_PAGE_SIZE, offset }), [id, offset]);
  if (chunks.loading && !chunks.data) return <LoadingView />;
  if (chunks.error && !chunks.data) return <ErrorView message={chunks.error} onRetry={chunks.reload} />;
  if (!chunks.data || chunks.data.items.length === 0) return <EmptyView title="No chunks yet" />;
  return (
    <>
      <ul className="space-y-2">
        {chunks.data.items.map((chunk) => (
          <li key={chunk.chunk_index} className="rounded-md border border-slate-200">
            <details>
              <summary className="min-h-11 cursor-pointer px-3 py-2 text-sm font-medium">
                #{chunk.chunk_index} · pages {chunk.start_page}
                {chunk.end_page !== chunk.start_page && `–${chunk.end_page}`} · {formatNumber(chunk.token_count)} tokens
                {chunk.section_title && ` · ${chunk.section_title}`}
              </summary>
              <p className="whitespace-pre-wrap break-words border-t border-slate-200 p-3 text-sm text-slate-700">{chunk.content}</p>
            </details>
          </li>
        ))}
      </ul>
      <Pager offset={offset} limit={CHUNK_PAGE_SIZE} total={chunks.data.total} onChange={setOffset} />
    </>
  );
}

function JobsTab({ id }: { id: number }) {
  const jobs = useLiveData(() => ingestionApi.documentJobs(id), [id]);
  const actions = useRowActions(jobs.reload);
  const { isAdmin } = useRole();
  if (jobs.loading && !jobs.data) return <LoadingView />;
  if (jobs.error && !jobs.data) return <ErrorView message={jobs.error} onRetry={jobs.reload} />;
  if (!jobs.data || jobs.data.items.length === 0) return <EmptyView title="No jobs for this document" />;
  return (
    <>
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />
      <JobListTable
        label="Jobs"
        jobs={jobs.data.items}
        canRetry={isAdmin}
        retryDisabled={actions.busy}
        onRetry={(job) => actions.request({ action: 'retry', id: job.id, fileName: job.file_name })}
      />
    </>
  );
}

export function DocumentDetailPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const [tab, setTab] = useState<Tab>('pages');
  const validId = Number.isInteger(id) && id > 0;
  const document = useLiveData(() => (validId ? ingestionApi.document(id) : Promise.reject(new Error('Invalid document id'))), [id]);

  if (document.loading && !document.data) return <LoadingView />;
  if (document.error && !document.data) return <ErrorView message={document.error} onRetry={document.reload} />;
  if (!document.data) return null;
  const doc = document.data;

  return (
    <>
      <PageHeader
        title={doc.file_name}
        subtitle={doc.matter_name ?? undefined}
        actions={
          <Link to="/documents" className="inline-flex min-h-11 items-center rounded-md border border-slate-300 px-4 text-sm font-medium hover:bg-slate-100">
            Back to documents
          </Link>
        }
      />
      <Card className="mb-6">
        <dl className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
          <div><dt className="text-slate-600">Status</dt><dd className="mt-1"><StatusBadge status={doc.job_status ?? doc.version_status} /></dd></div>
          <div><dt className="text-slate-600">Version</dt><dd className="mt-1">{doc.version_number === null ? '—' : `v${doc.version_number}`}</dd></div>
          <div><dt className="text-slate-600">Pages</dt><dd className="mt-1">{formatNumber(doc.page_count)}</dd></div>
          <div><dt className="text-slate-600">Chunks / embeddings</dt><dd className="mt-1">{formatNumber(doc.chunk_count)} / {formatNumber(doc.embedding_count)}</dd></div>
          <div><dt className="text-slate-600">Type</dt><dd className="mt-1">{doc.file_type}</dd></div>
          <div><dt className="text-slate-600">Uploaded</dt><dd className="mt-1">{formatDateTime(doc.created_at)}</dd></div>
          <div><dt className="text-slate-600">Completed</dt><dd className="mt-1">{formatDateTime(doc.completed_at)}</dd></div>
          {doc.latest_job && (
            <div>
              <dt className="text-slate-600">Latest job</dt>
              <dd className="mt-1 flex flex-wrap items-center gap-1">
                <StatusBadge status={doc.latest_job.status} />
                <RollbackBadge job={doc.latest_job} />
              </dd>
            </div>
          )}
        </dl>
      </Card>
      <ValidationPanel documentId={id} jobId={doc.latest_job?.id ?? null} />
      <VersionsPanel versions={doc.versions} />

      <div role="tablist" aria-label="Document sections" className="mb-4 flex gap-2">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={`min-h-11 rounded-md px-4 text-sm font-medium ${tab === item.id ? 'bg-blue-700 text-white' : 'border border-slate-300 bg-white hover:bg-slate-100'}`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <Card>
        {tab === 'pages' && <PagesTab id={id} />}
        {tab === 'chunks' && <ChunksTab id={id} />}
        {tab === 'jobs' && <JobsTab id={id} />}
      </Card>
    </>
  );
}
