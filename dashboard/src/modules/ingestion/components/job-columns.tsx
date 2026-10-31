import { Link } from 'react-router-dom';
import { formatDateTime } from '../../../lib/format';
import { Button } from '../../../ui/button';
import type { Column } from '../../../ui/paged-table';
import { StatusBadge } from '../../../ui/status-badge';
import type { JobRow } from '../services/ingestion-types';
import { RollbackBadge } from './rollback-badge';

interface JobColumnOptions {
  /** Retry is a write action: hidden unless the viewer is an admin. */
  canRetry: boolean;
  retryDisabled: boolean;
  onRetry: (job: JobRow) => void;
}

export function buildJobColumns({ canRetry, retryDisabled, onRetry }: JobColumnOptions): Column<JobRow>[] {
  return [
    { header: 'File', cell: (job) => <span title={job.file_name} className="font-medium">{job.file_name}</span>, clamp: true, width: 'w-56' },
    { header: 'Status', cell: (job) => <StatusBadge status={job.status} /> },
    { header: 'Rollback / warnings', cell: (job) => <RollbackBadge job={job} /> },
    { header: 'Stage', cell: (job) => job.current_stage ?? '—', clamp: true, width: 'w-40' },
    { header: 'Error', cell: (job) => <span title={job.error_message ?? undefined}>{job.error_message ?? '—'}</span>, clamp: true, width: 'w-72' },
    { header: 'Retries', cell: (job) => job.retry_count },
    { header: 'Updated', cell: (job) => formatDateTime(job.updated_at), className: 'whitespace-nowrap' },
    {
      header: 'Actions',
      cell: (job) => (
        <div className="flex gap-2">
          <Link
            to={`/pipeline?job=${job.id}`}
            className="inline-flex min-h-11 items-center rounded-md border border-slate-300 px-3 text-sm font-medium hover:bg-slate-100"
          >
            Details
          </Link>
          {canRetry && (
            <Button disabled={retryDisabled} onClick={() => onRetry(job)}>
              Retry
            </Button>
          )}
        </div>
      ),
    },
  ];
}
