import type { ReactNode } from 'react';
import type { Kpi, KpiKey } from '../types';

const STYLE: Record<KpiKey, { color: string; chip: string; icon: ReactNode }> = {
  questions: {
    color: '#3b82f6', chip: 'bg-[#dbeafe]',
    icon: <path d="M4 5h16v10H9l-5 4z" />,
  },
  petitions: {
    color: '#22c55e', chip: 'bg-[#dcfce7]',
    icon: <><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></>,
  },
  voice: {
    color: '#ef4444', chip: 'bg-[#fee2e2]',
    icon: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>,
  },
  documents: {
    color: '#eab308', chip: 'bg-[#fef9c3]',
    icon: <path d="M3 6h7l2 2h9v11H3z" />,
  },
};

/** A ring that shows this item's share of all the activity counted in the four cards. */
function Gauge({ percent, color }: { percent: number; color: string }) {
  const r = 24;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 64 64" className="h-16 w-16 shrink-0 -rotate-90" role="img" aria-label={`${percent}% of all activity`}>
      <circle cx="32" cy="32" r={r} fill="none" stroke={color} strokeOpacity="0.18" strokeWidth="8" />
      <circle cx="32" cy="32" r={r} fill="none" stroke={color} strokeWidth="8" strokeLinecap="round" strokeDasharray={`${(percent / 100) * c} ${c}`} />
      <text x="32" y="36" textAnchor="middle" fontSize="13" fontWeight="700" fill={color} transform="rotate(90 32 32)">{percent}%</text>
    </svg>
  );
}

export function KpiCard({ kpi, share }: { kpi: Kpi; share: number }) {
  const style = STYLE[kpi.key];
  const up = kpi.changePct >= 0;
  return (
    <div className={`kpi-${kpi.key} flex items-center justify-between gap-3 rounded-lg border border-[#e1dfdd] bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.06)]`}>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span aria-hidden="true" className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${style.chip}`}>
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke={style.color} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{style.icon}</svg>
          </span>
          <p className="truncate text-[13px] font-medium text-[#616161]">{kpi.label}</p>
        </div>
        <p className="mt-2 text-[32px] font-semibold leading-9 text-[#242424]">{kpi.value}</p>
        <p className={`mt-1 text-sm font-semibold ${up ? 'text-[#0e700e]' : 'text-[#b10e1c]'}`}>
          {up ? '↑ +' : '↓ '}{kpi.changePct}% <span className="font-normal text-[#8a8886]">vs previous</span>
        </p>
      </div>
      <Gauge percent={share} color={style.color} />
    </div>
  );
}
