import { formatLabel } from '../../../lib/format';
import type { JobRow } from '../services/ingestion-types';

type Job = Pick<JobRow, 'status' | 'rollback_status' | 'warnings'>;

interface Outcome {
  tone: string;
  title: string;
  detail?: string;
}

function describeOutcome(job: Job): Outcome | null {
  switch (job.status) {
    case 'COMPLETED':
      return { tone: 'border-green-300 bg-green-50 text-green-900', title: 'Completed with no warnings' };
    case 'COMPLETED_WITH_WARNINGS':
      return {
        tone: 'border-amber-300 bg-amber-50 text-amber-900',
        title: `Completed with ${job.warnings.length} warning${job.warnings.length === 1 ? '' : 's'}`,
        detail: 'Indexed, but only warning-level issues were found. Review them below.',
      };
    case 'FAILED':
      return {
        tone: 'border-red-300 bg-red-50 text-red-900',
        title: 'Failed — a mandatory check did not pass',
        detail: `Partial data rollback: ${formatLabel(job.rollback_status)}.`,
      };
    case 'DEAD_LETTER':
      return {
        tone: 'border-rose-900 bg-rose-100 text-rose-950',
        title: 'Dead-lettered — retries exhausted',
        detail: 'This job needs a manual retry from Errors & Retries.',
      };
    default:
      return null;
  }
}

export function OutcomeBanner({ job }: { job: Job }) {
  const outcome = describeOutcome(job);
  if (!outcome) return null;
  return (
    <div role="status" className={`rounded-md border p-3 text-sm ${outcome.tone}`}>
      <p className="font-semibold">{outcome.title}</p>
      {outcome.detail && <p className="mt-1">{outcome.detail}</p>}
      {job.warnings.length > 0 && (
        <ul className="mt-2 list-inside list-disc break-words">
          {job.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
