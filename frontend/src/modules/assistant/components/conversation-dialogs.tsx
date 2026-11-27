import { useEffect, useRef, useState, type FormEvent } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { Button } from '../../../ui/button';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { text } from '../../ask/labels';
import { H } from '../history-labels';
import type { ConversationSummary } from '../history-types';
import { displayTitle } from '../lib/history-format';
import { CancelButton, DialogShell } from './dialog-shell';
import { ShareDialog } from './share-dialog';

const MAX_TITLE = 120;

/** Changes a conversation's title. The list shows the new title only after the save has succeeded. */
function RenameDialog({ title, onSave, onClose }: { title: string; onSave: (title: string) => Promise<void>; onClose: () => void }) {
  const initial = displayTitle(title);
  const [value, setValue] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const clean = value.trim();
  const canSave = clean !== '' && clean !== initial && !saving;

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSave) return;
    setSaving(true);
    setError(null);
    try {
      await onSave(clean);
      onClose();
    } catch (caught) {
      setError(errorMessage(caught));
      setSaving(false);
    }
  };

  return (
    <DialogShell title={text(H.renameTitle)} onClose={saving ? () => undefined : onClose}
      footer={
        <>
          <CancelButton label={text(H.cancel)} onClick={onClose} disabled={saving} />
          <Button type="submit" form="rename-form" disabled={!canSave}>{text(saving ? H.saving : H.save)}</Button>
        </>
      }>
      <form id="rename-form" onSubmit={(event) => void submit(event)}>
        <label htmlFor="rename-input" className="text-sm font-semibold text-[#323130]">{text(H.renameLabel)}</label>
        <input id="rename-input" ref={input} value={value} maxLength={MAX_TITLE} onChange={(event) => setValue(event.target.value)} disabled={saving}
          className="mt-1.5 h-10 w-full rounded border border-[#d1d1d1] px-3 text-sm text-[#201f1e] outline-none focus:border-[#0f6cbd] focus:ring-1 focus:ring-[#0f6cbd]" />
        {error && <p role="alert" className="mt-2 text-sm text-[#a4262c]">{error}</p>}
      </form>
    </DialogShell>
  );
}

export interface DialogRequest {
  kind: 'rename' | 'share' | 'delete';
  item: ConversationSummary;
}

/** Whichever dialog a conversation's menu asked for: Rename (a form), Share (a read-only link), or Delete (a confirmation first). */
export function ConversationActionDialogs({ request, onRename, onDelete, onClose }: {
  request: DialogRequest; onRename: (id: string, title: string) => Promise<void>; onDelete: (id: string) => Promise<void>; onClose: () => void;
}) {
  const { item } = request;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (request.kind === 'rename') return <RenameDialog title={item.title} onSave={(title) => onRename(item.id, title)} onClose={onClose} />;
  if (request.kind === 'share') return <ShareDialog item={item} onClose={onClose} />;

  const confirm = async () => {
    setBusy(true);
    try {
      await onDelete(item.id);
      onClose();
    } catch (caught) {
      setError(errorMessage(caught));
      setBusy(false);
    }
  };
  return (
    <ConfirmDialog title={text(H.deleteTitle)} confirmLabel={text(H.delete)} busy={busy} onCancel={onClose} onConfirm={() => void confirm()}
      message={`“${displayTitle(item.title)}” ${text(H.deleteMessage)}${error ? ` ${error}` : ''}`} />
  );
}
