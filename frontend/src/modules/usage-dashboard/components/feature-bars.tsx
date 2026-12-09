import type { FeatureShare } from '../types';

const COLORS = ['#0f6cbd', '#7b4fb8', '#107c10', '#ca5010', '#038387'];
const ICONS: Record<string, string> = { qa: '💬', petition: '📄', search: '🔎', voice: '🎙️' };

/** Top features as labelled progress bars. */
export function FeatureBars({ features }: { features: FeatureShare[] }) {
  return (
    <ul className="space-y-3">
      {features.map((f, i) => (
        <li key={f.key} className="flex items-center gap-3">
          <span aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-lg" style={{ background: `${COLORS[i % COLORS.length]}1a` }}>{ICONS[f.key] ?? '•'}</span>
          <div className="min-w-0 flex-1">
            <div className="flex justify-between text-sm"><span className="truncate text-[#242424]">{f.label}</span><span className="font-semibold text-[#242424]">{f.percent}%</span></div>
            <div className="mt-1 h-2 overflow-hidden rounded-full bg-[#edebe9]"><div className="h-full rounded-full" style={{ width: `${f.percent}%`, background: COLORS[i % COLORS.length] }} /></div>
          </div>
        </li>
      ))}
    </ul>
  );
}
