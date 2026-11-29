import type { Kpi } from '../types';

/** Builds the plain-language lines from the KPI changes, so the backend only has to send numbers. */
export function buildInsights(kpis: Kpi[]): { icon: string; text: string }[] {
  const by = (key: Kpi['key']) => kpis.find((kpi) => kpi.key === key);
  const more = (pct: number) => (pct >= 0 ? 'more' : 'fewer');
  const lines: { icon: string; text: string }[] = [];
  const q = by('questions');
  const v = by('voice');
  const p = by('petitions');
  if (q) lines.push({ icon: '📈', text: `You asked ${Math.abs(q.changePct)}% ${more(q.changePct)} questions than the previous period.` });
  if (v) lines.push({ icon: '🎙️', text: `Voice mode usage ${v.changePct >= 0 ? 'increased' : 'decreased'} by ${Math.abs(v.changePct)}%.` });
  if (p) lines.push({ icon: '📄', text: `You generated ${p.value} petitions, ${Math.abs(p.changePct)}% ${more(p.changePct)} than the previous period.` });
  return lines;
}

export function InsightsPanel({ kpis }: { kpis: Kpi[] }) {
  const insights = buildInsights(kpis);
  return (
    <ul className="grid grid-cols-1 gap-3 lg:grid-cols-3">
      {insights.map((insight) => (
        <li key={insight.text} className="flex items-center gap-3 text-sm text-[#242424]">
          <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[#deecf9] text-lg">
            {insight.icon}
          </span>
          {insight.text}
        </li>
      ))}
    </ul>
  );
}
