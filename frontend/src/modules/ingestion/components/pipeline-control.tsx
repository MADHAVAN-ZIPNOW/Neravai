import { useState } from 'react';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { errorMessage } from '../../../lib/api-client';
import { formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { StatCard } from '../../../ui/stat-card';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { PipelineBacklog, RunResult } from '../services/ingestion-types';
import { ActionNotice } from './action-notice';
import { FreshStartDialog } from './fresh-start-dialog';

type Notice = { tone: 'good' | 'bad'; text: string } | null;

const BATCH_CHOICES = [1, 5, 10, 25, 50, 100, 250, 500, 1000];
const ALL_REMAINING = 0; // the select's value for "everything left"

/** How many files this run loads: the chosen number, or everything left, never more than what is left. */
function filesToLoad(choice: number, backlog: PipelineBacklog): number {
  return Math.min(choice === ALL_REMAINING ? backlog.remaining : choice, backlog.remaining);
}

/** The plan the Run button will carry out, in the order it happens. */
function planText(backlog: PipelineBacklog, choice: number): string {
  const steps = [
    `1. Resume ${backlog.parked_jobs} stuck job(s).`,
    `2. Read ${backlog.rerun_documents} document(s) with unreadable or missing text again.`,
    `3. Load ${formatNumber(filesToLoad(choice, backlog))} of the ${formatNumber(backlog.remaining)} unprocessed files.`,
  ];
  return `${steps.join(' ')} Photos and ID cards are held in the Images tab, not processed.`;
}

function resultText(result: RunResult): string {
  const parts = [`${result.resumed} resumed`, `${result.rerun} re-read`, `${result.copied} file(s) loaded`];
  if (result.failed) parts.push(`${result.failed} could not be copied`);
  const left = result.remaining === null ? '' : ` ${formatNumber(result.remaining)} files left.`;
  return `Pipeline started: ${parts.join(', ')}.${left}${result.note ? ` Not loaded: ${result.note}.` : ''}`;
}

/** Where the pipeline stands, and the one button that moves work forward (admin only). */
export function PipelineControl() {
  const backlog = useLiveData(ingestionApi.backlog, []);
  const { isAdmin } = useRole();
  const [asking, setAsking] = useState(false);
  const [fresh, setFresh] = useState(false);
  const [batchChoice, setBatchChoice] = useState(BATCH_CHOICES[0]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const data = backlog.data;

  async function run() {
    setBusy(true);
    try {
      const count = data ? filesToLoad(batchChoice, data) : 0;
      setNotice({ tone: 'good', text: resultText(await ingestionApi.runPipeline(Math.max(count, 1))) });
      backlog.reload();
    } catch (caught) {
      setNotice({ tone: 'bad', text: errorMessage(caught) });
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  if (backlog.loading && !data) return <LoadingView />;
  if (backlog.error && !data) return <ErrorView message={backlog.error} onRetry={backlog.reload} />;
  if (!data) return null;
  const nothingToDo = data.parked_jobs === 0 && data.rerun_documents === 0 && (data.remaining === 0 || !data.source_available);

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <ActionNotice notice={notice} onDismiss={() => setNotice(null)} />
      {data.queue_available === false && (
        <div role="status" className="flex shrink-0 items-start gap-2.5 rounded-md border border-[#fde8a3] bg-[#fffcf0] px-3 py-2 text-sm text-[#835b00]">
          <span aria-hidden className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-[#eaa300] text-[10px] font-bold text-white">!</span>
          <span><strong className="font-semibold">Job queue is offline.</strong> The counts below are current, but runs start once the queue service is back.</span>
        </div>
      )}
      {/* The buttons come first: in a short window the card clips from the bottom, and they must never be the part cut off. */}
      {isAdmin ? (
        <div className="flex shrink-0 flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-slate-700" htmlFor="batch-size">
            Files per run
            <select
              id="batch-size"
              value={batchChoice}
              onChange={(event) => setBatchChoice(Number(event.target.value))}
              className="min-h-11 rounded-md border border-slate-300 bg-white px-2 text-sm"
            >
              {BATCH_CHOICES.map((size) => (
                <option key={size} value={size}>{formatNumber(size)}</option>
              ))}
              <option value={ALL_REMAINING}>All remaining ({formatNumber(data.remaining)})</option>
            </select>
          </label>
          <Button disabled={busy || nothingToDo} onClick={() => setAsking(true)}>
            Run pipeline
          </Button>
          <Button variant="secondary" disabled={busy} onClick={() => setFresh(true)}>
            Start fresh…
          </Button>
          {nothingToDo && <span className="text-sm text-slate-600">Nothing to run right now.</span>}
        </div>
      ) : (
        <p className="shrink-0 text-sm text-slate-600">Running the pipeline needs the admin role.</p>
      )}
      <div className="grid shrink-0 grid-cols-2 gap-2 lg:grid-cols-4">
        <StatCard label="Stuck jobs" value={formatNumber(data.parked_jobs)} tone={data.parked_jobs > 0 ? 'warn' : 'default'} />
        <StatCard label="To read again" value={formatNumber(data.rerun_documents)} tone={data.rerun_documents > 0 ? 'warn' : 'default'} />
        <StatCard label="Unfinished jobs" value={formatNumber(data.unfinished_jobs)} />
        <StatCard label="Files not loaded" value={`${formatNumber(data.remaining)} / ${formatNumber(data.source_total)}`} />
      </div>
      <p className="shrink-0 text-xs text-slate-600">
        Stuck = unfinished and untouched for 10 minutes, usually after a restart. To read again = text that is unreadable or missing.
        {data.parked_files.length > 0 && ` Waiting: ${data.parked_files.join(', ')}.`}
      </p>
      {!data.source_available && <p role="alert" className="shrink-0 text-sm text-red-700">The source folder is not mounted, so files cannot be loaded.</p>}
      {fresh && (
        <FreshStartDialog
          onCancel={() => setFresh(false)}
          onDone={(result) => {
            setFresh(false);
            setNotice({ tone: 'good', text: `Started fresh: ${formatNumber(result.removed.documents)} documents and ${formatNumber(result.removed.chunks)} chunks removed. Old files moved to ${result.archive_folder}. Press Run pipeline to load again.` });
            backlog.reload();
          }}
        />
      )}
      {asking && (
        <ConfirmDialog title="Run the pipeline?" message={planText(data, batchChoice)} confirmLabel="Run" confirmVariant="primary" busy={busy} onConfirm={run} onCancel={() => setAsking(false)} />
      )}
    </div>
  );
}
