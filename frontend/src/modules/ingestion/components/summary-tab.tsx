import type { ReactNode } from 'react';
import { formatDateTime, formatNumber } from '../../../lib/format';
import { StatusBadge } from '../../../ui/status-badge';
import type { DocumentDetail } from '../services/ingestion-types';
import { RollbackBadge } from './rollback-badge';

function Item({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 rounded-md bg-slate-50 p-3">
      <dt className="text-xs text-slate-600">{label}</dt>
      <dd className="mt-1 line-clamp-2 break-words text-sm font-medium text-slate-900">{children}</dd>
    </div>
  );
}

/** All the headline facts at once, laid out across the width. */
export function SummaryTab({ doc }: { doc: DocumentDetail }) {
  return (
    <dl className="grid grid-cols-2 content-start gap-3 md:grid-cols-3 xl:grid-cols-4">
      <Item label="Status">
        <StatusBadge status={doc.job_status ?? doc.version_status} />
      </Item>
      <Item label="Version">{doc.version_number === null ? '—' : `v${doc.version_number}`}</Item>
      <Item label="Versions">{doc.versions.length}</Item>
      <Item label="Type">{doc.file_type}</Item>
      <Item label="Pages">{formatNumber(doc.page_count)}</Item>
      <Item label="Chunks">{formatNumber(doc.chunk_count)}</Item>
      <Item label="Embeddings">{formatNumber(doc.embedding_count)}</Item>
      <Item label="Matter">{doc.matter_name ?? '—'}</Item>
      <Item label="Uploaded">{formatDateTime(doc.created_at)}</Item>
      <Item label="Completed">{formatDateTime(doc.completed_at)}</Item>
      <Item label="Current stage">{doc.current_stage ?? '—'}</Item>
      {doc.latest_job && (
        <Item label="Latest job">
          <span className="flex flex-wrap items-center gap-1">
            <StatusBadge status={doc.latest_job.status} />
            <RollbackBadge job={doc.latest_job} />
          </span>
        </Item>
      )}
    </dl>
  );
}
