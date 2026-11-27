import type { Kpi, KpiKey } from '../types';
import { Sparkline } from './sparkline';

const STYLE: Record<KpiKey, { icon: string; chip: string; color: string }> = {
  questions: { icon: '💬', chip: 'bg-violet-100', color: '#7c3aed' },
  petitions: { icon: '📄', chip: 'bg-blue-100', color: '#2563eb' },
  voice: { icon: '🎙️', chip: 'bg-emerald-100', color: '#059669' },
  documents: { icon: '📁', chip: 'bg-orange-100', color: '#ea580c' },
};

export function KpiCard({ kpi }: { kpi: Kpi }) {
  const style = STYLE[kpi.key];
  const up = kpi.changePct >= 0;
  return (
    <div className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full text-xl ${style.chip}`}>
          {style.icon}
        </span>
        <div className="min-w-0">
          <p className="truncate text-3xl font-bold text-slate-900">{kpi.value}</p>
          <p className="truncate text-sm text-slate-600">{kpi.label}</p>
        </div>
      </div>
      <div className="mt-2 flex items-end gap-2">
        <p className={`shrink-0 text-sm font-semibold ${up ? 'text-green-700' : 'text-red-700'}`}>
          {up ? '↑ +' : '↓ '}
          {kpi.changePct}%
        </p>
        <div className="min-w-0 flex-1">
          <Sparkline values={kpi.series} color={style.color} id={kpi.key} />
        </div>
      </div>
    </div>
  );
}
