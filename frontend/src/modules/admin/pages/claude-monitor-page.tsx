import { useCallback, useEffect, useState } from 'react';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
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
      <p className="mt-3 text-xs text-[#605e5c]">Health score <span className="font-semibold text-[#242424]">{account.status === 'Unknown' ? '–' : account.health}</span></p>
    </div>
  );
}

/** Read-only: which Claude account is in use, how full each one is, and which has room. Nothing here changes the account. */
export function ClaudeMonitorPage() {
  const [data, setData] = useState<ClaudeMonitor | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async (refresh = false) => {
    setBusy(true);
    try { setData(await fetchClaudeMonitor(refresh)); setError(null); } catch (caught) { setError(errorText(caught)); } finally { setBusy(false); }
  }, []);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 60000);
    return () => window.clearInterval(timer);
  }, [load]);

  return (
    <AdminOnly>
      <div className="mx-auto flex h-full max-w-6xl flex-col gap-4 overflow-y-auto pr-1">
        <PageHeader title="Claude Monitor" subtitle="Which Claude account is in use, how full each one is, and where there is room" />
        {error && <p role="alert" className="rounded border border-[#f1bbbb] bg-[#fdf3f4] px-3 py-1.5 text-sm text-[#a4262c]">{error}</p>}
        {data && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#e1dfdd] bg-white px-4 py-3">
              <p className="text-sm text-[#242424]">
                Right now everyone on the shared Claude is on <strong>{data.using ?? 'no account'}</strong>.
                {data.suggestion ? <span className="ml-2 font-medium text-[#8a6100]">{data.suggestion}</span> : <span className="ml-2 text-[#605e5c]">Plenty of room: nothing to switch.</span>}
              </p>
              <Button onClick={() => void load(true)} disabled={busy}>{busy ? 'Checking…' : 'Check now'}</Button>
            </div>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
              {data.accounts.map((account) => <AccountCard key={account.id ?? 'default'} account={account} />)}
            </div>
            {!data.accounts.length && <Card title="No Claude accounts"><p className="text-sm text-[#616161]">Add one on the Claude access page.</p></Card>}
            <p className="text-xs text-[#8a8886]">View only. Moving everyone to another account is done in Team Pulse (it switches when an account passes {data.switch_at_percent}%). Numbers are read from each plan's own limits and refresh every minute.</p>
          </>
        )}
      </div>
    </AdminOnly>
  );
}
