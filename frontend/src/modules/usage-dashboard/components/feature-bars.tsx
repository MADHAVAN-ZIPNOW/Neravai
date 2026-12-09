import type { FeatureShare } from '../types';

const COLORS = ['#60a5fa', '#f87171', '#facc15', '#4ade80', '#60a5fa'];
const ENDS = ['#2563eb', '#dc2626', '#f59e0b', '#16a34a', '#2563eb'];
const ICONS: Record<string, JSX.Element> = {
  qa: <path d="M4 5h16v10H9l-5 4z" />,
  petition: <><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></>,
  search: <><circle cx="11" cy="11" r="6" /><path d="m20 20-4.5-4.5" /></>,
  voice: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>,
};

/** Top features as labelled progress bars. */
export function FeatureBars({ features }: { features: FeatureShare[] }) {
  return (
    <ul className="flex h-full flex-col justify-around gap-2">
      {features.map((f, i) => (
        <li key={f.key} className="flex items-center gap-3">
          <span aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-lg" style={{ background: `${COLORS[i % COLORS.length]}1a` }}><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke={ENDS[i % ENDS.length]} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{ICONS[f.key] ?? <circle cx="12" cy="12" r="3" />}</svg></span>
          <div className="min-w-0 flex-1">
            <div className="flex justify-between text-sm"><span className="truncate text-[#242424]">{f.label}</span><span className="font-semibold text-[#242424]">{f.percent}%</span></div>
            <div className="mt-1 h-2 overflow-hidden rounded-full bg-[#edebe9]"><div className="h-full rounded-full" style={{ width: `${f.percent}%`, background: `linear-gradient(90deg, ${ENDS[i % ENDS.length]}, ${COLORS[i % COLORS.length]})` }} /></div>
          </div>
        </li>
      ))}
    </ul>
  );
}
