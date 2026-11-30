import type { FeatureShare } from '../types';

const COLORS = ['#0f6cbd', '#7b4fb8', '#107c10', '#ca5010', '#038387'];

export function FeaturesDonut({ features }: { features: FeatureShare[] }) {
  const radius = 62;
  const circumference = 2 * Math.PI * radius;
  const top = features[0];
  let offset = 0;
  return (
    <div className="flex h-full flex-wrap content-center items-center justify-center gap-6">
      <svg viewBox="0 0 160 160" role="img" aria-label="Share of usage by feature" className="h-40 w-40 shrink-0 -rotate-90">
        {features.map((feature, index) => {
          const length = (feature.percent / 100) * circumference;
          const circle = (
            <circle
              key={feature.key}
              cx="80"
              cy="80"
              r={radius}
              fill="none"
              stroke={COLORS[index % COLORS.length]}
              strokeWidth="22"
              strokeDasharray={`${length} ${circumference - length}`}
              strokeDashoffset={-offset}
            />
          );
          offset += length;
          return circle;
        })}
        {top && (
          <g transform="rotate(90 80 80)">
            <text x="80" y="82" textAnchor="middle" fontSize="26" fontWeight="700" fill="#242424">
              {top.percent}%
            </text>
            <text x="80" y="100" textAnchor="middle" fontSize="11" fill="#616161">
              {top.label}
            </text>
          </g>
        )}
      </svg>
      <ul className="min-w-40 flex-1 space-y-2 text-sm">
        {features.map((feature, index) => (
          <li key={feature.key} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: COLORS[index % COLORS.length] }} />
            <span className="min-w-0 flex-1 truncate text-slate-800">{feature.label}</span>
            <span className="font-semibold text-slate-900">{feature.percent}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
