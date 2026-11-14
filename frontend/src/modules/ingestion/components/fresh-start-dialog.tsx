import { useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { FreshStartPreview, FreshStartResult } from '../services/ingestion-types';

const CONFIRM_PHRASE = 'START FRESH';

interface FreshStartDialogProps {
  onDone: (result: FreshStartResult) => void;
  onCancel: () => void;
}

function Summary({ preview }: { preview: FreshStartPreview }) {
  const archived = Object.values(preview.files).reduce((sum, count) => sum + count, 0);
  return (
    <div className="space-y-2 text-sm text-slate-700">
      <p>
        <b>Emptied:</b> the vector DB and everything the pipeline recorded: {formatNumber(preview.documents)} documents,{' '}
        {formatNumber(preview.pages)} pages, {formatNumber(preview.chunks)} chunks ({formatNumber(preview.vectors)} vectors),{' '}
        {formatNumber(preview.jobs)} jobs.
      </p>
      <p>
        <b>Moved, not deleted:</b> the pipeline's {formatNumber(archived)} file copies (processed, failed, quarantine, images) go to{' '}
        <span className="break-all font-mono text-xs">{preview.archive_folder}</span>. Delete that folder yourself when you are sure.
      </p>
      <p>
        <b>Untouched:</b> your unprocessed source files, user accounts and the audit log. Afterwards press <b>Run pipeline</b> to load from the beginning.
      </p>
    </div>
  );
}

/** The last stop before the wipe: exact counts, what is kept, and a phrase to type. */
export function FreshStartDialog({ onDone, onCancel }: FreshStartDialogProps) {
  const [preview, setPreview] = useState<FreshStartPreview | null>(null);
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    ingestionApi.freshStartPreview().then(setPreview).catch((caught: unknown) => setError(errorMessage(caught)));
  }, []);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      onDone(await ingestionApi.startFresh(typed));
    } catch (caught) {
      setError(errorMessage(caught));
      setBusy(false);
    }
  }

  const blocked = preview?.blocked_reason ?? null;
  const ready = preview !== null && blocked === null && typed.trim() === CONFIRM_PHRASE;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div role="dialog" aria-modal="true" aria-label="Start fresh" className="w-full max-w-lg rounded-lg bg-white p-6 shadow-xl">
        <h2 className="text-lg font-semibold text-slate-900">Start fresh?</h2>
        <div className="mt-3">
          {!preview && !error && <LoadingView label="Counting what would be removed…" />}
          {preview && <Summary preview={preview} />}
        </div>
        {blocked && <p role="alert" className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">{blocked}</p>}
        {error && <p role="alert" className="mt-3 break-words text-sm text-red-700">{error}</p>}
        <label className="mt-4 block text-sm font-medium text-slate-800" htmlFor="fresh-start-phrase">
          Type {CONFIRM_PHRASE} to confirm
        </label>
        <input
          id="fresh-start-phrase"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          autoComplete="off"
          className="mt-1 min-h-11 w-full rounded-md border border-slate-300 px-3 text-sm"
        />
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel</Button>
          <Button variant="danger" disabled={!ready || busy} onClick={confirm}>{busy ? 'Working…' : 'Start fresh'}</Button>
        </div>
      </div>
    </div>
  );
}
