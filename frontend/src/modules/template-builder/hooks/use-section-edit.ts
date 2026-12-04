import { useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { templateBuilderApi } from '../services/template-builder-api';

interface SectionEditOptions {
  buildId: string;
  sectionId: string;
  /** Called after a save or a revert so the open build is fetched again and every tab shows the new text. */
  onChanged: () => void;
}

/** Editing one section's text: the draft, the server's refusal (kept in plain words) and the save / revert calls. */
export function useSectionEdit({ buildId, sectionId, onChanged }: SectionEditOptions) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function start(currentText: string) {
    setDraft(currentText);
    setError(null);
    setEditing(true);
  }

  function cancel() {
    setEditing(false);
    setError(null);
  }

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      setEditing(false);
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught)); // the draft stays in the box, so nothing the lawyer typed is lost
    } finally {
      setBusy(false);
    }
  }

  return {
    editing,
    draft,
    setDraft,
    busy,
    error,
    start,
    cancel,
    save: () => run(() => templateBuilderApi.editSection(buildId, sectionId, draft)),
    revert: () => run(() => templateBuilderApi.revertSection(buildId, sectionId)),
  };
}
