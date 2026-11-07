import { StatusBadge } from '../../../ui/status-badge';
import type { DocumentRow } from '../services/ingestion-types';

type StatusFields = Pick<DocumentRow, 'job_status' | 'version_status' | 'chunk_count'>;

/** A finished document with no chunks has nothing searchable, so "Completed" would mislead. */
export function isFinishedButEmpty(doc: StatusFields): boolean {
  const status = doc.job_status ?? doc.version_status;
  return (status === 'COMPLETED' || status === 'COMPLETED_WITH_WARNINGS') && doc.chunk_count === 0;
}

export function DocumentStatus({ doc }: { doc: StatusFields }) {
  if (!isFinishedButEmpty(doc)) return <StatusBadge status={doc.job_status ?? doc.version_status} />;
  return (
    <span className="inline-flex items-center gap-1.5" title="The pipeline finished, but no page passed the quality checks, so nothing from this file is searchable. Open it to review the pages.">
      <StatusBadge status="NEEDS_REVIEW" />
      <span className="whitespace-nowrap text-xs text-slate-600">· 0 chunks</span>
    </span>
  );
}
