import { formatLabel } from '../lib/format';

const GREEN = new Set(['COMPLETED', 'ACTIVE', 'ACCEPTED', 'APPROVED', 'ok', 'live', 'running']);
const AMBER = new Set([
  'COMPLETED_WITH_WARNINGS',
  'OCR_REVIEW',
  'REVIEW',
  'NEEDS_REVIEW',
  'TABLE_NEEDS_REVIEW',
  'QUEUED',
  'ROLLED_BACK',
  'connecting',
]);
const RED = new Set(['FAILED', 'ROLLBACK_FAILED', 'OCR_FAILED', 'down', 'offline', 'stopped']);
const GREY = new Set(['SUPERSEDED', 'ARCHIVED', 'REJECTED', 'NOT_NEEDED']);

function toneClasses(status: string): string {
  if (status === 'DEAD_LETTER') return 'bg-rose-800 text-white';
  if (GREEN.has(status)) return 'bg-green-100 text-green-800';
  if (AMBER.has(status)) return 'bg-amber-100 text-amber-800';
  if (RED.has(status)) return 'bg-red-100 text-red-800';
  if (GREY.has(status)) return 'bg-slate-200 text-slate-700';
  return 'bg-blue-100 text-blue-800';
}

export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-slate-400">—</span>;
  return (
    <span className={`inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${toneClasses(status)}`}>
      {formatLabel(status)}
    </span>
  );
}
