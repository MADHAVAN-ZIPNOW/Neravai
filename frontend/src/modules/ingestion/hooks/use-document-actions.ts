import { useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { ingestionApi } from '../services/ingestion-api';

export type RowAction = 'retry' | 'reprocess' | 'delete';

export interface ActionTarget {
  action: RowAction;
  id: number;
  fileName: string;
}

const SUCCESS_TEXT: Record<RowAction, string> = {
  retry: 'Job queued for retry',
  reprocess: 'Document queued for reprocessing',
  delete: 'Document deleted',
};

function runAction({ action, id }: ActionTarget) {
  if (action === 'retry') return ingestionApi.retryJob(id);
  if (action === 'reprocess') return ingestionApi.reprocessDocument(id);
  return ingestionApi.deleteDocument(id);
}

/** Retry runs immediately; reprocess and delete wait for a confirmation. */
export function useRowActions(onDone: () => void) {
  const [pending, setPending] = useState<ActionTarget | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ tone: 'good' | 'bad'; text: string } | null>(null);

  async function execute(target: ActionTarget) {
    setBusy(true);
    try {
      await runAction(target);
      setNotice({ tone: 'good', text: `${SUCCESS_TEXT[target.action]}: ${target.fileName}` });
      onDone();
    } catch (caught) {
      setNotice({ tone: 'bad', text: errorMessage(caught) });
    } finally {
      setBusy(false);
      setPending(null);
    }
  }

  function request(target: ActionTarget) {
    setNotice(null);
    if (target.action === 'retry') void execute(target);
    else setPending(target);
  }

  return {
    pending,
    busy,
    notice,
    request,
    confirm: () => (pending ? execute(pending) : undefined),
    cancel: () => setPending(null),
    dismissNotice: () => setNotice(null),
  };
}
