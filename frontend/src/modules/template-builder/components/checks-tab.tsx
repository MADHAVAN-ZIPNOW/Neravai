import { PagedList } from '../../../ui/paged-list';
import { EmptyView } from '../../../ui/view-states';
import type { BuildCheck, BuildFlag } from '../types';

const CHECK_TONE: Record<BuildCheck['status'], string> = {
  pass: 'bg-green-100 text-green-800',
  warn: 'bg-amber-100 text-amber-800',
  fail: 'bg-red-100 text-red-800',
};
const FLAG_TONE: Record<BuildFlag['severity'], string> = {
  info: 'bg-blue-100 text-blue-800',
  warning: 'bg-amber-100 text-amber-800',
  blocker: 'bg-red-100 text-red-800',
};

interface Entry {
  key: string;
  tone: string;
  tag: string;
  title: string;
  text: string;
}

/** Flags first (blockers on top), then the pass/warn/fail checks. */
function toEntries(checks: BuildCheck[], flags: BuildFlag[]): Entry[] {
  const flagged = [...flags].sort((a, b) => Number(b.severity === 'blocker') - Number(a.severity === 'blocker'));
  return [
    ...flagged.map((flag, index) => ({
      key: `f${index}`,
      tone: FLAG_TONE[flag.severity],
      tag: flag.severity,
      title: flag.code.replace(/_/g, ' '),
      text: flag.section ? `${flag.message} (${flag.section})` : flag.message,
    })),
    ...checks.map((check, index) => ({
      key: `c${index}`,
      tone: CHECK_TONE[check.status],
      tag: check.status,
      title: check.name,
      text: check.details,
    })),
  ];
}

export function ChecksTab({ checks, flags }: { checks: BuildCheck[]; flags: BuildFlag[] }) {
  return (
    <PagedList
      items={toEntries(checks, flags)}
      itemHeight={64}
      rowKey={(entry) => entry.key}
      empty={<EmptyView title="No checks recorded yet" />}
      renderItem={(entry) => (
        <div className="flex h-full items-center gap-3 px-1">
          <span className={`w-16 shrink-0 rounded-full px-2 py-0.5 text-center text-xs font-medium ${entry.tone}`}>{entry.tag}</span>
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-slate-900" title={entry.title}>
              {entry.title}
            </p>
            <p className="line-clamp-2 break-words text-xs text-slate-600" title={entry.text}>
              {entry.text}
            </p>
          </div>
        </div>
      )}
    />
  );
}
