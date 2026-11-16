import { useCallback, useRef, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { chunk, planUpload, type FileIssue } from '../lib/check-files';
import { templateBuilderApi } from '../services/template-builder-api';
import type { BatchLimits, BuildSummary } from '../types';

export type UploadPhase = 'idle' | 'sending' | 'done';

export interface BatchUpload {
  phase: UploadPhase;
  /** 'zip' when one ZIP was sent: the server unpacks it, so the builds appear in the batch later. */
  kind: 'files' | 'zip';
  /** Files sent so far, and files that will be sent (after the client-side check). */
  sent: number;
  total: number;
  batchId: number | null;
  accepted: BuildSummary[];
  /** Skipped by the check, refused by the server, or already uploaded before. */
  issues: FileIssue[];
  error: string | null;
  start: (files: File[]) => void;
}

interface Options {
  limits: BatchLimits | null;
  /** Called after every chunk so the builds list refreshes while a large batch is still going up. */
  onChanged: () => void;
  /** Called once everything is sent; `sentCount` is how many files were sent (after the check). */
  onFinished: (accepted: BuildSummary[], sentCount: number) => void;
}

/** Sends one ZIP, or the chosen files in chunks of the server's size, one request after the other, all into one batch. */
export function useBatchUpload({ limits, onChanged, onFinished }: Options): BatchUpload {
  const [phase, setPhase] = useState<UploadPhase>('idle');
  const [kind, setKind] = useState<'files' | 'zip'>('files');
  const [sent, setSent] = useState(0);
  const [total, setTotal] = useState(0);
  const [batchId, setBatchId] = useState<number | null>(null);
  const [accepted, setAccepted] = useState<BuildSummary[]>([]);
  const [issues, setIssues] = useState<FileIssue[]>([]);
  const [error, setError] = useState<string | null>(null);
  const running = useRef(false);

  const start = useCallback(
    (files: File[]) => {
      if (!limits || running.current || files.length === 0) return;
      running.current = true;
      const { zip, ok, skipped } = planUpload(files, limits);
      const count = zip ? 1 : ok.length;
      setKind(zip ? 'zip' : 'files');
      setPhase(count > 0 ? 'sending' : 'done');
      setSent(0);
      setTotal(count);
      setAccepted([]);
      setIssues(skipped);
      setError(null);
      setBatchId(null);

      void (async () => {
        let currentBatch: number | null = null;
        let sentCount = 0;
        const allAccepted: BuildSummary[] = [];
        const allIssues: FileIssue[] = [...skipped];
        try {
          if (zip) {
            const response = await templateBuilderApi.uploadZip(zip);
            currentBatch = response.batch_id;
            sentCount = 1;
            setBatchId(currentBatch);
            setSent(1);
            onChanged();
          } else {
            const groups = chunk(ok, limits.files_per_request);
            for (const [index, group] of groups.entries()) {
              const isLast = index === groups.length - 1; // a single chunk is also the last one
              const response = await templateBuilderApi.uploadBatch(group, currentBatch, isLast);
              currentBatch = response.batch_id;
              sentCount += group.length;
              allAccepted.push(...response.accepted.map((item) => item.build));
              allIssues.push(
                ...response.duplicates.map((item) => ({ fileName: item.file_name, reason: item.reason, kind: 'duplicate' as const })),
                ...response.rejected.map((item) => ({ fileName: item.file_name, reason: item.reason, kind: 'rejected' as const })),
              );
              setBatchId(currentBatch);
              setSent(sentCount);
              setAccepted([...allAccepted]);
              setIssues([...allIssues]);
              onChanged();
            }
          }
        } catch (caught) {
          setError(errorMessage(caught)); // for a bad ZIP this is the server's own message (not a zip, encrypted, too large...)
        } finally {
          running.current = false;
          setPhase('done');
          onFinished(allAccepted, sentCount);
        }
      })();
    },
    [limits, onChanged, onFinished],
  );

  return { phase, kind, sent, total, batchId, accepted, issues, error, start };
}
