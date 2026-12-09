import { useCallback, useEffect, useState } from 'react';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { TrendBars } from '../../usage-dashboard/components/trend-bars';
import { fetchUsageDashboard } from '../../usage-dashboard/services/usage-service';
import type { UsageDashboardData } from '../../usage-dashboard/types';
import { fetchClaudeMonitor, type ClaudeMonitor, type LimitWindow, type MonitorAccount } from '../services/admin-api';
import { AdminOnly, errorText } from './admin-guard';

const TONE = { Healthy: 'bg-[#dff6dd] text-[#0e700e]', Warning: 'bg-[#fff4ce] text-[#8a6100]', Critical: 'bg-[#fde7e9] text-[#a4262c]', Unknown: 'bg-[#edebe9] text-[#605e5c]' } as const;
const BAR = (pct: number) => (pct >= 90 ? '#d13438' : pct >= 70 ? '#e8a33d' : '#107c10');

function resetsIn(epoch: number | null): string {
  if (!epoch) return '';
  const minutes = Math.max(0, Math.round((epoch * 1000 - Date.now()) / 60000));
  if (minutes < 60) return `resets in ${minutes} min`;
  if (minutes < 2880) return `resets in ${Math.round(minutes / 60)} h`;
  return `resets in ${Math.round(minutes / 1440)} days`;
}

function Window({ label, value }: { label: string; value: LimitWindow | null }) {
  const pct = value?.used_percent ?? 0;
  return (
    <div>
      <div className="flex justify-between text-xs text-[#605e5c]"><span>{label}</span><span>{value ? `${pct}% used · ${resetsIn(value.resets_at)}` : 'not available'}</span></div>
      <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-[#edebe9]"><div className="h-full rounded-full transition-all" style={{ width: `${Math.min(100, pct)}%`, background: BAR(pct) }} /></div>
    </div>
  );
}

function AccountCard({ account }: { account: MonitorAccount }) {
  return (
    <div className={`rounded-lg border bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.06)] ${account.active ? 'border-[#0f6cbd] ring-1 ring-[#0f6cbd]' : 'border-[#e1dfdd]'}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-[15px] font-semibold text-[#242424]">{account.label}</p>
          <p className="text-xs text-[#8a8886]">…{account.hint}{account.own_users ? ` · ${account.own_users} own user${account.own_users > 1 ? 's' : ''}` : ''}</p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          {account.active && <span className="rounded-full bg-[#0f6cbd] px-2 py-0.5 text-xs font-semibold text-white">In use now</span>}
          <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${TONE[account.status]}`}>{account.status}</span>
        </div>
      </div>
      <div className="mt-4 space-y-3">
        <Window label="5-hour window" value={account.five_hour} />
        <Window label="Weekly window" value={account.seven_day} />
      </div>
      <p className="mt-3 h-12 text-xs text-[#605e5c]">Health score</p>
    </div>
  );
}

function Ring({ value, color }: { value: number; color: string }) {
  const r = 22;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 56 56" className="h-14 w-14 -rotate-90" aria-hidden="true">
      <circle cx="28" cy="28" r={r} fill="none" stroke="#edebe9" strokeWidth="6" />
      <circle cx="28" cy="28" r={r} fill="none" stroke={color} strokeWidth="6" strokeLinecap="round" strokeDasharray={`${(value / 100) * c} ${c}`} />
      <text x="28" y="32" textAnchor="middle" fontSize="13" fontWeight="700" fill="#242424" transform="rotate(90 28 28)">{value}</text>
    </svg>
  );
}

function Stat({ label, value, hint, color }: { label: string; value: string; hint?: string; color: string }) {
  return (
    <div className="rounded-lg border border-[#e1dfdd] bg-white px-4 py-3 shadow-[0_1px_2px_rgba(0,0,0,0.06)]">
      <p className="text-xs font-medium text-[#605e5c]">{label}</p>
      <p className="mt-1 text-2xl font-semibold" style={{ color }}>{value}</p>
      {hint && <p className="truncate text-[11px] text-[#8a8886]">{hint}</p>}
    </div>
  );
}

const fuller = (a: MonitorAccount) => Math.max(a.five_hour?.used_percent ?? 0, a.seven_day?.used_percent ?? 0);

/** Read-only: which Claude account is in use, how full each one is, and which has room. Nothing here changes the account. */
export function ClaudeMonitorPage() {
  const [data, setData] = useState<ClaudeMonitor | null>(null);
  const [usage, setUsage] = useState<UsageDashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<string>('all');
  const load = useCallback(async (refresh = false) => {
    setBusy(true);
    try { setData(await fetchClaudeMonitor(refresh)); setError(null); } catch (caught) { setError(errorText(caught)); } finally { setBusy(false); }
    fetchUsageDashboard({ range: '30d', feature: 'all' }).then(setUsage).catch(() => undefined);
  }, []);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 60000);
    return () => window.clearInterval(timer);
  }, [load]);

  const accounts = data?.accounts ?? [];
  const shown = picked === 'all' ? accounts : accounts.filter((a) => a.label === picked);
  const known = accounts.filter((a) => a.status !== 'Unknown');
  const highest = known.length ? Math.max(...known.map(fuller)) : null;
  const kpi = (key: string) => usage?.kpis.find((k) => k.key === key);

  return (
    <AdminOnly>
      <div className="mx-auto flex h-full max-w-7xl flex-col gap-4">
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold text-[#242424]">Claude Operations Dashboard</h1>
            <p className="text-sm text-[#616161]">Which Claude account is in use, how full each one is, and where there is room</p>
          </div>
          <Button onClick={() => void load(true)} disabled={busy}>{busy ? 'Checking…' : '↻ Refresh'}</Button>
        </div>
        {error && <p role="alert" className="rounded border border-[#f1bbbb] bg-[#fdf3f4] px-3 py-1.5 text-sm text-[#a4262c]">{error}</p>}
        {data && (
          <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#e1dfdd] bg-white px-4 py-3">
              <p className="text-sm text-[#242424]">
                Right now everyone on the shared Claude is on <strong>{data.using ?? 'no account'}</strong>.
                {data.suggestion ? <span className="ml-2 font-medium text-[#8a6100]">{data.suggestion}</span> : <span className="ml-2 text-[#605e5c]">Plenty of room: nothing to switch.</span>}
              </p>
            </div>
            <div role="tablist" aria-label="Account" className="flex flex-wrap gap-2">
              {['all', ...accounts.map((a) => a.label)].map((name) => (
                <button key={name} role="tab" aria-selected={picked === name} onClick={() => setPicked(name)}
                  className={`rounded-full border px-4 py-1.5 text-sm ${picked === name ? 'border-[#0f6cbd] bg-[#0f6cbd] font-semibold text-white' : 'border-[#d1d1d1] bg-white text-[#323130] hover:bg-[#f3f2f1]'}`}>
                  {name === 'all' ? 'All accounts' : name}
                </button>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
              <Stat label="Claude accounts" value={String(accounts.length)} color="#0f6cbd" />
              <Stat label="In use now" value={data.using ?? '–'} color="#5c2e91" />
              <Stat label="Fullest window" value={highest === null ? '–' : `${highest}%`} hint={`switch at ${data.switch_at_percent}%`} color={highest !== null && highest >= 70 ? '#d13438' : '#107c10'} />
              <Stat label="Healthy accounts" value={`${accounts.filter((a) => a.status === 'Healthy').length}/${accounts.length}`} color="#107c10" />
              <Stat label="Questions (30 days)" value={kpi('questions')?.value ?? '–'} color="#0f6cbd" />
              <Stat label="Voice (30 days)" value={kpi('voice')?.value ?? '–'} color="#7b4fb8" />
            </div>
            {usage && usage.timeseries.length > 0 && (
              <Card title="Usage over time">
                <div className="h-56"><TrendBars points={usage.timeseries} /></div>
              </Card>
            )}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
              {shown.map((account) => (
                <div key={account.id ?? 'default'} className="relative">
                  <AccountCard account={account} />
                  <div className="absolute bottom-3 right-4"><Ring value={account.status === 'Unknown' ? 0 : account.health} color={account.status === 'Critical' ? '#d13438' : account.status === 'Warning' ? '#e8a33d' : '#107c10'} /></div>
                </div>
              ))}
            </div>
            {!accounts.length && <Card title="No Claude accounts"><p className="text-sm text-[#616161]">Add one on the Claude access page.</p></Card>}
            <p className="text-xs text-[#8a8886]">View only. Moving everyone to another account is done in Team Pulse (it switches when an account passes {data.switch_at_percent}%). Numbers are read from each plan's own limits and refresh every minute.</p>
          </div>
        )}
      </div>
    </AdminOnly>
  );
}
