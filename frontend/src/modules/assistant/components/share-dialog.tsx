import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { Button } from '../../../ui/button';
import { Spinner } from '../../../ui/view-states';
import { text } from '../../ask/labels';
import { H } from '../history-labels';
import type { ConversationSummary, ShareState } from '../history-types';
import { displayTitle, when } from '../lib/history-format';
import { historyApi } from '../services/history-api';
import { CancelButton, DialogShell } from './dialog-shell';

/** The link a token makes: a public, read-only page of this website. */
const linkOf = (token: string) => `${window.location.origin}/shared/${token}`;

/**
 * Share a conversation the way other AI chats do: a read-only link to a copy of the conversation as it is now. The owner can copy it, replace it with a
 * newer copy (the old link then stops working) or stop sharing. The page behind the link shows questions, answers and source NAMES, never a document or a quote.
 */
export function ShareDialog({ item, onClose }: { item: ConversationSummary; onClose: () => void }) {
  const [state, setState] = useState<ShareState | null>(null);
  const [busy, setBusy] = useState<'checking' | 'creating' | 'stopping' | null>('checking');
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let current = true;
    historyApi.getShare(item.id)
      .then((found) => current && setState(found))
      .catch((caught) => current && setError(errorMessage(caught)))
      .finally(() => current && setBusy(null));
    return () => {
      current = false;
    };
  }, [item.id]);

  const create = useCallback(async () => {
    setBusy('creating');
    setError(null);
    setCopied(false);
    try {
      setState(await historyApi.createShare(item.id));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  }, [item.id]);

  const stop = async () => {
    setBusy('stopping');
    setError(null);
    try {
      await historyApi.revokeShare(item.id);
      setState({ shared: false, token: null, sharedAt: null });
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  const copy = async () => {
    if (!state?.token) return;
    try {
      await navigator.clipboard.writeText(linkOf(state.token));
      setCopied(true);
    } catch {
      document.querySelector<HTMLInputElement>('#share-link')?.select(); // no clipboard access (plain http): the link is selected, press Ctrl+C
    }
  };

  const shared = state?.shared === true && state.token !== null;
  const working = busy !== null;

  return (
    <DialogShell title={text(H.shareTitle)} onClose={onClose}
      footer={
        <>
          {!shared && <Button disabled={working} onClick={() => void create()}>{text(busy === 'creating' ? H.shareCreating : H.shareCreate)}</Button>}
          {shared && <Button variant="secondary" disabled={working} onClick={() => void create()}>{text(busy === 'creating' ? H.shareCreating : H.shareUpdate)}</Button>}
          {shared && <Button variant="danger" disabled={working} onClick={() => void stop()}>{text(H.shareStop)}</Button>}
          <CancelButton label={text(H.close)} onClick={onClose} />
        </>
      }>
      <p className="truncate text-sm font-semibold capitalize text-[#323130]" title={displayTitle(item.title)}>{displayTitle(item.title)}</p>

      {busy === 'checking' ? (
        <div className="mt-4 flex items-center gap-2 text-sm text-[#605e5c]" role="status"><Spinner size={18} />{text(H.shareChecking)}</div>
      ) : (
        <>
          {shared && state?.token ? (
            <div className="mt-3 rounded-lg border border-[#9fd89f] bg-[#dff6dd] px-3 py-2 text-sm text-[#0e700e]" role="status">
              <p className="font-semibold">{text(H.shareActive)}</p>
              {state.sharedAt && <p className="mt-0.5 text-xs">{text(H.shareCreatedOn)}: {when(state.sharedAt)}</p>}
              <label htmlFor="share-link" className="sr-only">{text(H.shareLink)}</label>
              <div className="mt-2 flex gap-2">
                <input id="share-link" readOnly value={linkOf(state.token)} onFocus={(event) => event.currentTarget.select()}
                  className="h-9 min-w-0 flex-1 rounded border border-[#9fd89f] bg-white px-2 text-xs text-[#201f1e]" />
                <Button variant="secondary" className="min-h-9 shrink-0 px-3" onClick={() => void copy()}>{text(copied ? H.shareCopied : H.shareCopy)}</Button>
              </div>
            </div>
          ) : (
            <p className="mt-3 text-sm text-[#424242]">{text(H.shareIntro)}</p>
          )}
          <div role="note" className="mt-3 rounded-lg border border-[#ffe8a3] bg-[#fff4ce] px-3 py-2 text-sm text-[#835b00]">{text(H.shareWarn)}</div>
          <p className="mt-4 text-xs font-semibold uppercase tracking-wide text-[#605e5c]">{text(H.shareSafeguards)}</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm text-[#424242]">
            <li>{text(H.shareP1)}</li>
            <li>{text(H.shareP2)}</li>
            <li>{text(H.shareP3)}</li>
            <li>{text(H.shareP4)}</li>
          </ul>
        </>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-[#a4262c]">{error}</p>}
    </DialogShell>
  );
}
