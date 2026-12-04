import { useCallback, useEffect, useState } from 'react';
import { apiRequest, errorMessage } from '../../../lib/api-client';
import { Button } from '../../../ui/button';
import { Modal } from '../../../ui/modal';
import { templateBuilderApi } from '../services/template-builder-api';

interface Change { section_id: string; section_name: string; before: string; after: string }
interface Update { template_id: string; template_name: string; label: string; version: string; base_version: string; changes: Change[] }

/** Word-level difference: removed words red and struck, added words green (enough for a reviewer to see each correction). */
function diff(before: string, after: string): { word: string; kind: 'same' | 'removed' | 'added' }[] {
  const a = before.split(/\s+/).filter(Boolean);
  const b = after.split(/\s+/).filter(Boolean);
  const table = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) table[i][j] = a[i] === b[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
  }
  const out: { word: string; kind: 'same' | 'removed' | 'added' }[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { out.push({ word: a[i], kind: 'same' }); i += 1; j += 1; }
    else if (j < b.length && (i >= a.length || table[i][j + 1] >= table[i + 1][j])) { out.push({ word: b[j], kind: 'added' }); j += 1; }
    else { out.push({ word: a[i], kind: 'removed' }); i += 1; }
  }
  return out;
}

function ChangeView({ change }: { change: Change }) {
  return (
    <div className="mb-3 rounded-lg border border-[#e1dfdd] bg-white p-3">
      <p className="mb-1.5 text-[13px] font-semibold text-[#242424]">{change.section_name}</p>
      <p className="text-sm leading-7">
        {diff(change.before, change.after).map((part, index) => (
          <span key={index} className={part.kind === 'removed' ? 'bg-[#fde7e9] text-[#b10e1c] line-through' : part.kind === 'added' ? 'bg-[#dff6dd] text-[#0e700e]' : 'text-[#424242]'}>
            {part.word}{' '}
          </span>
        ))}
      </p>
    </div>
  );
}

/** "Template updates waiting": draft versions (e.g. corrections Claude found while writing petitions) for an admin to review and approve. */
export function TemplateUpdates() {
  const [updates, setUpdates] = useState<Update[]>([]);
  const [open, setOpen] = useState<Update | null>(null);
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setUpdates((await apiRequest<{ updates: Update[] }>('/api/templates/updates')).updates);
    } catch {
      setUpdates([]); // not an admin, or not available: the bar simply does not show
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function approve(update: Update) {
    setBusy(true);
    setError(null);
    try {
      await templateBuilderApi.approve(update.template_id, 'Approved corrections to the template wording');
      setOpen(null);
      await load();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (updates.length === 0) return null;
  const first = updates[0];
  return (
    <>
      <div role="status" className="mb-3 flex shrink-0 flex-wrap items-center gap-3 rounded-lg border border-[#b4d6fa] bg-[#ebf3fc] px-4 py-2.5 text-sm text-[#0f548c]">
        <span aria-hidden className="flex h-5 w-5 items-center justify-center rounded-full bg-[#0f6cbd] text-xs font-bold text-white">{updates.length}</span>
        <span className="min-w-0 flex-1">
          <strong className="font-semibold">Template update{updates.length > 1 ? 's' : ''} waiting.</strong>{' '}
          {first.label} v{first.version}: {first.changes.length} section{first.changes.length > 1 ? 's' : ''} corrected by Claude while writing petitions.
        </span>
        <Button onClick={() => { setPage(0); setOpen(first); }}>Review</Button>
      </div>
      {open && (
        <Modal title={`${open.label}: v${open.base_version} → v${open.version}`} onClose={() => setOpen(null)}>
          <div className="flex h-full min-h-0 flex-col gap-3">
            <p className="shrink-0 text-sm text-[#616161]">Removed words are red, added words green. Approving makes v{open.version} the version every new petition uses; v{open.base_version} stays stored.</p>
            <div className="min-h-0 flex-1 overflow-hidden">
              <ChangeView change={open.changes[Math.min(page, open.changes.length - 1)]} />
            </div>
            <div className="flex shrink-0 items-center gap-2 text-sm text-[#616161]">
              <span>Section {Math.min(page, open.changes.length - 1) + 1} of {open.changes.length}</span>
              <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</Button>
              <Button variant="secondary" disabled={page >= open.changes.length - 1} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
            {error && <p role="alert" className="shrink-0 text-sm text-[#b10e1c]">{error}</p>}
            <div className="flex shrink-0 justify-end gap-2">
              <Button variant="secondary" onClick={() => setOpen(null)}>Later</Button>
              <Button disabled={busy} onClick={() => void approve(open)}>{busy ? 'Approving…' : `Approve v${open.version}`}</Button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
