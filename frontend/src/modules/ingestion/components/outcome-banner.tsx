import { formatLabel } from '../../../lib/format';
import type { JobRow } from '../services/ingestion-types';

type Job = Pick<JobRow, 'status' | 'rollback_status' | 'warnings'>;

interface Outcome {
  tone: string;
  text: string;
}

function describeOutcome(job: Job): Outcome | null {
  switch (job.status) {
    case 'COMPLETED':
      return { tone: 'border-green-300 bg-green-50 text-green-900', text: 'Completed with no warnings.' };
    case 'COMPLETED_WITH_WARNINGS':
      return {
        tone: 'border-amber-300 bg-amber-50 text-amber-900',
        text: `Completed with ${job.warnings.length} warning${job.warnings.length === 1 ? '' : 's'} (see the Warnings tab). Indexed, but review them.`,
      };
    case 'FAILED':
      return {
        tone: 'border-red-300 bg-red-50 text-red-900',
        text: `Failed: a mandatory check did not pass. Partial data rollback: ${formatLabel(job.rollback_status)}.`,
      };
    case 'DEAD_LETTER':
      return {
        tone: 'border-rose-900 bg-rose-100 text-rose-950',
        text: 'Dead-lettered: retries exhausted. Needs a manual retry from Errors & Retries.',
      };
    default:
      return null;
  }
}

/** One-line final outcome (kept to one line so the page never needs to scroll). */
export function OutcomeBanner({ job }: { job: Job }) {
  const outcome = describeOutcome(job);
  if (!outcome) return null;
  return (
    <p role="status" title={outcome.text} className={`shrink-0 truncate rounded-md border px-3 py-2 text-sm font-medium ${outcome.tone}`}>
      {outcome.text}
    </p>
  );
}
