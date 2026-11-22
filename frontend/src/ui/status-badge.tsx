import { formatLabel } from '../lib/format';

const GREEN = new Set(['COMPLETED', 'ACTIVE', 'ACCEPTED', 'APPROVED', 'approved', 'ok', 'live', 'running', 'saved', 'ready_for_review']);
const AMBER = new Set([
  'COMPLETED_WITH_WARNINGS',
  'OCR_REVIEW',
  'REVIEW',
  'NEEDS_REVIEW',
  'TABLE_NEEDS_REVIEW',
  'QUEUED',
  'ROLLED_BACK',
  'connecting',
  'ready_for_legal_review',
  'reviewed',
]);
const RED = new Set(['FAILED', 'ROLLBACK_FAILED', 'OCR_FAILED', 'DEAD_LETTER', 'down', 'offline', 'stopped', 'failed', 'blocked']);
const GREY = new Set(['SUPERSEDED', 'ARCHIVED', 'REJECTED', 'NOT_NEEDED', 'draft', 'DRAFT', 'discarded']);

/** Microsoft-list style status: a small coloured dot and plain text (as SharePoint, Planner and Dynamics show it). */
function dotColor(status: string): string {
  if (GREEN.has(status)) return 'bg-[#107c10]';
  if (AMBER.has(status)) return 'bg-[#eaa300]';
  if (RED.has(status)) return 'bg-[#c50f1f]';
  if (GREY.has(status)) return 'bg-[#8a8886]';
  return 'bg-[#0f6cbd]';
}

export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-[#a19f9d]">—</span>;
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap text-[13px] text-[#242424]">
      <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${dotColor(status)}`} />
      {formatLabel(status)}
    </span>
  );
}
