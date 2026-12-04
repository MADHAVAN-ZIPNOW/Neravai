import { templateBuilderApi } from '../services/template-builder-api';
import type { BatchStatus } from '../types';
import { usePolledData } from './use-polled-data';

/** A ZIP is still being unpacked by the server, so more petitions are about to appear in the batch. */
export function isUnpacking(status: BatchStatus): boolean {
  return status.unpack_status === 'queued' || status.unpack_status === 'running';
}

/**
 * True while a ZIP is being unpacked, builds of the batch are queued or running, or the same-kind comparison is under way.
 * A batch that was never closed (the upload stopped) has nothing more coming, so "waiting" only counts as busy once closed.
 */
export function isBatchBusy(status: BatchStatus): boolean {
  const comparing = status.refine_status === 'running' || (status.refine_status === 'waiting' && status.closed);
  return isUnpacking(status) || status.queued + status.running > 0 || comparing;
}

/** Counts and comparison progress of one batch; refreshes every ~3 s while it is busy. */
export function useBatchStatus(batchId: string | null) {
  return usePolledData<BatchStatus | null>(
    () => (batchId === null ? Promise.resolve(null) : templateBuilderApi.batch(batchId)),
    (status) => status !== null && isBatchBusy(status),
    batchId,
  );
}
