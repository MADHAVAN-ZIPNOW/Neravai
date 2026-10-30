import { Link } from 'react-router-dom';
import { formatDateTime } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import type { JobRow } from '../services/ingestion-types';
import { RollbackBadge } from './rollback-badge';

interface JobListTableProps {
  jobs: JobRow[];
  label: string;
  /** Retry is a write action: hidden unless the viewer is an admin. */
  canRetry: boolean;
  onRetry: (job: JobRow) => void;
  retryDisabled?: boolean;
}

export function JobListTable({ jobs, label, canRetry, onRetry, retryDisabled = false }: JobListTableProps) {
  return (
    <Table label={label}>
      <thead>
        <tr>
          <Th>File</Th>
          <Th>Status</Th>
          <Th>Rollback / warnings</Th>
          <Th>Stage</Th>
          <Th>Error</Th>
          <Th>Retries</Th>
          <Th>Updated</Th>
          <Th>Actions</Th>
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {jobs.map((job) => (
          <tr key={job.id}>
            <Td className="max-w-xs break-words font-medium">{job.file_name}</Td>
            <Td>
              <StatusBadge status={job.status} />
            </Td>
            <Td>
              <RollbackBadge job={job} />
            </Td>
            <Td>{job.current_stage ?? '—'}</Td>
            <Td className="max-w-md whitespace-pre-wrap break-words">{job.error_message ?? '—'}</Td>
            <Td>{job.retry_count}</Td>
            <Td className="whitespace-nowrap">{formatDateTime(job.updated_at)}</Td>
            <Td>
              <div className="flex flex-wrap gap-2">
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
            </Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
