import { useState } from 'react';
import { errorMessage } from '../../../lib/api-client';

type Notice = { tone: 'good' | 'bad'; text: string } | null;
type ImageCall = () => Promise<{ done: number; missing: number }>;

/** Runs OK / Not OK / Put back, tells the person what happened, then lets the page refresh. */
export function useImageActions(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);

  async function run(label: string, call: ImageCall) {
    setBusy(true);
    try {
      const result = await call();
      const missing = result.missing ? `, ${result.missing} no longer in the folder` : '';
      setNotice({ tone: 'good', text: `${label}: ${result.done} image(s)${missing}` });
      onDone();
    } catch (caught) {
      setNotice({ tone: 'bad', text: errorMessage(caught) });
    } finally {
      setBusy(false);
    }
  }

  return { busy, notice, run, dismissNotice: () => setNotice(null) };
}
