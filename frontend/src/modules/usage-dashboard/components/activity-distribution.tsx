import type { ConversationSummary } from '../../assistant/history-types';

const ROWS = [
  { kind: 'chat', label: 'Chat questions', color: '#0f6cbd' },
  { kind: 'ask', label: 'Document answers', color: '#7b4fb8' },
  { kind: 'draft', label: 'Petition drafts', color: '#e8a33d' },
] as const;

/** How the saved conversations split by kind. */
export function ActivityDistribution({ items }: { items: ConversationSummary[] }) {
  const counts = ROWS.map((r) => items.filter((i) => i.kinds.includes(r.kind)).length);
  const total = counts.reduce((a, b) => a + b, 0);
  const r = 34;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="flex h-full items-center justify-center gap-6">
      <svg viewBox="0 0 100 100" role="img" aria-label="Conversations by kind" className="h-24 w-24 shrink-0 -rotate-90">
        <circle cx="50" cy="50" r={r} fill="none" stroke="#edebe9" strokeWidth="14" />
        {total > 0 && ROWS.map((row, i) => {
          const len = (counts[i] / total) * c;
          const el = <circle key={row.kind} cx="50" cy="50" r={r} fill="none" stroke={row.color} strokeWidth="14" strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-offset} />;
          offset += len;
          return el;
        })}
      </svg>
      <ul className="space-y-1.5 text-sm">
        {ROWS.map((row, i) => (
          <li key={row.kind} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: row.color }} />
            <span className="min-w-28 text-[#323130]">{row.label}</span>
            <span className="font-semibold text-[#242424]">{total ? Math.round((counts[i] / total) * 100) : 0}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
