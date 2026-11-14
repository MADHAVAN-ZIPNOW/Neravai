import { StatusBadge } from '../../../ui/status-badge';
import type { JobRow } from '../services/ingestion-types';

interface RollbackBadgeProps {
  job: Pick<JobRow, 'rollback_status' | 'warnings'>;
  /** Show "Not needed" too (detail views); list rows only flag real rollbacks. */
  showNotNeeded?: boolean;
}

/** Rollback outcome plus a warning count, so a row shows what happened to its partial data. */
export function RollbackBadge({ job, showNotNeeded = false }: RollbackBadgeProps) {
  const warningCount = job.warnings.length;
  const showRollback = job.rollback_status !== 'NOT_NEEDED' || showNotNeeded;
  if (!showRollback && warningCount === 0) return <span className="text-slate-400">—</span>;

  return (
    <span className="flex flex-wrap items-center gap-1">
      {showRollback && (
        <span title="Rollback status">
          <StatusBadge status={job.rollback_status} />
        </span>
      )}
      {warningCount > 0 && (
        <span title={job.warnings.join('\n')} className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-800">
          {warningCount} warning{warningCount === 1 ? '' : 's'}
        </span>
      )}
    </span>
  );
}
