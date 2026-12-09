import type { Kpi, KpiKey } from '../types';
import { KpiChart } from './kpi-chart';

const STYLE: Record<KpiKey, { icon: string; chip: string; color: string }> = {
  questions: { icon: '💬', chip: 'bg-[#deecf9]', color: '#0f6cbd' },
  petitions: { icon: '📄', chip: 'bg-[#dff6dd]', color: '#107c10' },
  voice: { icon: '🎙️', chip: 'bg-[#efe6fa]', color: '#7b4fb8' },
  documents: { icon: '📁', chip: 'bg-[#fdf0e6]', color: '#ca5010' },
};

export function KpiCard({ kpi }: { kpi: Kpi }) {
  const style = STYLE[kpi.key];
  const up = kpi.changePct >= 0;
  return (
    <div className={`kpi-${kpi.key} flex flex-col justify-between rounded-lg border border-[#e1dfdd] bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.06)]`}>
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-full text-xl ${style.chip}`}>
          {style.icon}
        </span>
        <div className="min-w-0">
          <p className="truncate text-[28px] font-semibold leading-9 text-[#242424]">{kpi.value}</p>
          <p className="truncate text-[13px] font-medium text-[#616161]">{kpi.label}</p>
        </div>
      </div>
      <div className="mt-2 flex items-end gap-2">
        <p className={`shrink-0 text-sm font-semibold ${up ? 'text-[#0e700e]' : 'text-[#b10e1c]'}`}>
          {up ? '↑ +' : '↓ '}
          {kpi.changePct}%
        </p>
        <div className="min-w-0 flex-1">
          <div className="h-12"><KpiChart kind={kpi.key} values={kpi.series} /></div>
        </div>
      </div>
    </div>
  );
}
