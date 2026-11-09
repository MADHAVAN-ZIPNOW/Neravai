import { useEffect, useState } from 'react';
import { formatNumber } from '../../../lib/format';
import type { OverviewMetrics } from '../services/ingestion-types';

const ACKNOWLEDGED_KEY = 'ingestion.allDone.acknowledged';
const STEADY_MS = 20_000; // "done" must hold this long, so a gap between two batches never fires the popup

/** Nothing is left to do: files arrived, none is in progress, no queue holds a job, every chunk has its vector. */
export function isAllDone(metrics: OverviewMetrics): boolean {
  return (
    metrics.files_received > 0 &&
    metrics.chunks_total > 0 &&
    metrics.in_progress === 0 &&
    metrics.queue_depth === 0 &&
    metrics.chunks_without_vector === 0
  );
}

/** Changes whenever more work has been finished, so the popup returns after the next completed load. */
export function doneSignature(metrics: OverviewMetrics): string {
  return `${metrics.files_received}-${metrics.vectors_total}`;
}

function readAcknowledged(): string | null {
  try {
    return window.localStorage.getItem(ACKNOWLEDGED_KEY);
  } catch {
    return null;
  }
}

function saveAcknowledged(signature: string): void {
  try {
    window.localStorage.setItem(ACKNOWLEDGED_KEY, signature);
  } catch {
    // Storage blocked (private window): the popup simply shows again next time.
  }
}

function SummaryLine({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-slate-100 py-1.5 text-sm">
      <dt className="text-slate-600">{label}</dt>
      <dd className="font-semibold text-slate-900">{formatNumber(value)}</dd>
    </div>
  );
}

/** "Hurray, we are done": shown once when the whole load has finished and stayed finished for a few seconds. */
export function AllDonePopup({ metrics }: { metrics: OverviewMetrics | null }) {
  const [acknowledged, setAcknowledged] = useState<string | null>(readAcknowledged);
  const [steady, setSteady] = useState(false);
  const signature = metrics ? doneSignature(metrics) : null;
  const finished = metrics !== null && isAllDone(metrics) && signature !== acknowledged;

  useEffect(() => {
    if (!finished) {
      setSteady(false);
      return undefined;
    }
    const timer = setTimeout(() => setSteady(true), STEADY_MS);
    return () => clearTimeout(timer);
  }, [finished, signature]);

  if (!finished || !steady || !metrics || !signature) return null;

  function close() {
    if (!signature) return;
    saveAcknowledged(signature);
    setAcknowledged(signature);
    setSteady(false);
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4" onClick={close}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="All files are done"
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-md rounded-xl bg-white p-6 text-center shadow-2xl"
      >
        <p className="text-5xl" aria-hidden="true">🎉</p>
        <h2 className="mt-2 text-2xl font-bold text-emerald-800">Hurray! We are done</h2>
        <p className="mt-1 text-sm text-slate-600">Every file has been processed and every chunk has its vector.</p>
        <dl className="mt-4 text-left">
          <SummaryLine label="Files received" value={metrics.files_received} />
          <SummaryLine label="In the vector DB" value={metrics.in_vector_db} />
          <SummaryLine label="Partly in the vector DB" value={metrics.partly_in_vector_db} />
          <SummaryLine label="Need review" value={metrics.needs_review} />
          <SummaryLine label="Failed, skipped or duplicate" value={metrics.failed_or_skipped} />
          <SummaryLine label="Chunks stored" value={metrics.chunks_total} />
          <SummaryLine label="Vectors stored" value={metrics.vectors_total} />
        </dl>
        <button
          type="button"
          autoFocus
          onClick={close}
          className="mt-5 min-h-11 w-full rounded-md bg-emerald-700 px-4 text-sm font-semibold text-white hover:bg-emerald-800"
        >
          Thank you
        </button>
      </div>
    </div>
  );
}
