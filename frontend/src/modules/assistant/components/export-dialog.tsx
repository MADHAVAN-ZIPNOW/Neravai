import { useEffect, useState } from 'react';
import { Button } from '../../../ui/button';
import { errorMessage } from '../../../lib/api-client';
import { assistantApi } from '../services/assistant-api';
import type { ExportFilters, ExportFormat, ExportTurn } from '../types';

interface Props {
  title: string;
  turns: ExportTurn[];
  onClose: () => void;
  onDone: (message: string) => void;
}

type Who = 'both' | 'user' | 'assistant';

const FORMATS: { id: ExportFormat; label: string; hint: string }[] = [
  { id: 'pdf', label: 'PDF', hint: 'Easy to read and print' },
  { id: 'docx', label: 'Word', hint: 'Editable document' },
  { id: 'csv', label: 'CSV', hint: 'Spreadsheet, one row per message' },
];
const WHO: { id: Who; label: string }[] = [
  { id: 'both', label: 'Everyone' }, { id: 'user', label: 'My questions' }, { id: 'assistant', label: 'AI answers' },
];

const field = 'h-9 w-full rounded border border-[#d1d1d1] px-2 text-sm text-[#201f1e] focus:border-[#0f6cbd] focus:outline-none';

/** Export the chat as PDF, Word or CSV, optionally limited to one speaker, a date range or a search word. */
export function ExportDialog({ title, turns, onClose, onDone }: Props) {
  const [format, setFormat] = useState<ExportFormat>('pdf');
  const [who, setWho] = useState<Who>('both');
  const [since, setSince] = useState('');
  const [until, setUntil] = useState('');
  const [contains, setContains] = useState('');
  const [metadata, setMetadata] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !busy) onClose(); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [busy, onClose]);

  const rangeBackwards = since !== '' && until !== '' && since > until;

  const submit = async () => {
    setBusy(true);
    setError(null);
    const filters: ExportFilters = {
      roles: who === 'both' ? ['user', 'assistant'] : [who],
      include_metadata: metadata,
      ...(since ? { since } : {}),
      ...(until ? { until: `${until}T23:59:59` } : {}),
      ...(contains.trim() ? { contains: contains.trim() } : {}),
    };
    try {
      await assistantApi.exportChat({ format, title, turns, filters });
      onDone(`Chat exported as ${FORMATS.find((f) => f.id === format)?.label}.`);
      onClose();
    } catch (caught) {
      setError(errorMessage(caught));
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label="Export chat">
      <div className="w-full max-w-md rounded-xl bg-white p-5 shadow-[0_12px_32px_rgba(0,0,0,0.25)]">
        <h2 className="text-base font-semibold text-[#201f1e]">Export chat</h2>
        <p className="mt-0.5 text-xs text-[#605e5c]">{turns.length} {turns.length === 1 ? 'message' : 'messages'} in this chat</p>

        <fieldset className="mt-4">
          <legend className="mb-1.5 text-xs font-semibold text-[#424242]">Format</legend>
          <div className="grid grid-cols-3 gap-2">
            {FORMATS.map((f) => (
              <label key={f.id} className={`cursor-pointer rounded-lg border px-3 py-2 text-center ${format === f.id ? 'border-[#0f6cbd] bg-[#ebf3fc]' : 'border-[#d1d1d1] hover:bg-[#f5f5f5]'}`}>
                <input type="radio" name="export-format" className="sr-only" checked={format === f.id} onChange={() => setFormat(f.id)} />
                <span className="block text-sm font-semibold text-[#201f1e]">{f.label}</span>
                <span className="block text-[11px] leading-4 text-[#605e5c]">{f.hint}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset className="mt-4 space-y-3">
          <legend className="mb-1.5 text-xs font-semibold text-[#424242]">Filters (optional)</legend>
          <label className="block text-xs text-[#605e5c]">Include
            <select className={`${field} mt-1`} value={who} onChange={(e) => setWho(e.target.value as Who)}>
              {WHO.map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs text-[#605e5c]">From date
              <input type="date" className={`${field} mt-1`} value={since} onChange={(e) => setSince(e.target.value)} />
            </label>
            <label className="block text-xs text-[#605e5c]">To date
              <input type="date" className={`${field} mt-1`} value={until} onChange={(e) => setUntil(e.target.value)} />
            </label>
          </div>
          {rangeBackwards && <p className="text-xs text-[#a4262c]">The "from" date is after the "to" date.</p>}
          <label className="block text-xs text-[#605e5c]">Only messages containing
            <input type="text" className={`${field} mt-1`} value={contains} maxLength={200} placeholder="e.g. rent" onChange={(e) => setContains(e.target.value)} />
          </label>
          <label className="flex items-center gap-2 text-sm text-[#201f1e]">
            <input type="checkbox" checked={metadata} onChange={(e) => setMetadata(e.target.checked)} />
            Include time and answer source
          </label>
        </fieldset>

        {error && <p role="alert" className="mt-3 rounded border border-[#f1bbbc] bg-[#fde7e9] px-3 py-1.5 text-sm text-[#a4262c]">{error}</p>}

        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={() => void submit()} disabled={busy || rangeBackwards || turns.length === 0}>{busy ? 'Exporting…' : 'Export'}</Button>
        </div>
      </div>
    </div>
  );
}
