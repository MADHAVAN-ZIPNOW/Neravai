import type { TimeseriesPoint } from '../types';

const SERIES = [
  { key: 'questions', label: 'Questions', color: '#60a5fa', to: '#2563eb' },
  { key: 'documents', label: 'Documents', color: '#facc15', to: '#f59e0b' },
] as const;
const MAX_GROUPS = 14;

function shortDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString('en', { month: 'short', day: 'numeric' });
}

/** Many days are summed into at most 14 groups, so the bars stay readable. */
function bucket(points: TimeseriesPoint[]): TimeseriesPoint[] {
  if (points.length <= MAX_GROUPS) return points;
  const size = Math.ceil(points.length / MAX_GROUPS);
  const out: TimeseriesPoint[] = [];
  for (let i = 0; i < points.length; i += size) {
    const part = points.slice(i, i + size);
    out.push({ date: part[0].date, questions: part.reduce((s, p) => s + p.questions, 0), documents: part.reduce((s, p) => s + p.documents, 0) });
  }
  return out;
}

/** Grouped bars: questions and documents for each day (or group of days). */
export function TrendBars({ points }: { points: TimeseriesPoint[] }) {
  const groups = bucket(points);
  const top = Math.max(...groups.flatMap((g) => [g.questions, g.documents]), 1);
  const max = Math.ceil(top / 4) * 4 || 4;
  const ticks = [1, 0.75, 0.5, 0.25, 0].map((f) => Math.round(max * f));
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="mb-2 flex justify-end gap-4 text-sm text-[#323130]">
        {SERIES.map((s) => (
          <span key={s.key} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: `linear-gradient(135deg, ${s.color}, ${s.to})` }} />
            {s.label}
          </span>
        ))}
      </div>
      <div className="flex min-h-0 flex-1 gap-2">
        <div className="flex flex-col justify-between pb-6 text-[11px] text-[#616161]">
          {ticks.map((t, i) => <span key={i}>{t}</span>)}
        </div>
        <div className="relative flex min-w-0 flex-1 items-end gap-1 border-b border-l border-[#edebe9] pb-0">
          {groups.map((g) => (
            <div key={g.date} className="flex h-full min-w-0 flex-1 flex-col justify-end" title={`${shortDate(g.date)}: ${g.questions} questions, ${g.documents} documents`}>
              <div className="flex flex-1 items-end justify-center gap-0.5">
                {SERIES.map((s) => (
                  <div key={s.key} className="w-full max-w-3 rounded-t" style={{ height: `${(g[s.key] / max) * 100}%`, minHeight: g[s.key] ? 2 : 0, background: `linear-gradient(180deg, ${s.color}, ${s.to})` }} />
                ))}
              </div>
              <span className="h-6 truncate pt-1 text-center text-[10px] text-[#616161]">{shortDate(g.date)}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
