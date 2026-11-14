import { useLiveData } from '../../../hooks/use-live-data';
import { ApiError } from '../../../lib/api-client';
import { ingestionApi } from '../services/ingestion-api';
import type { ValidationResults } from '../services/ingestion-types';

async function fetchValidation(documentId: number): Promise<ValidationResults | null> {
  try {
    return await ingestionApi.documentValidation(documentId);
  } catch (caught) {
    // 404 means the pipeline has not produced results for this document yet.
    if (caught instanceof ApiError && caught.status === 404) return null;
    throw caught;
  }
}

/** Validation results for a document's latest version; refreshes on live events of its job. */
export function useValidation(documentId: number, jobId: number | null) {
  return useLiveData(() => fetchValidation(documentId), [documentId], {
    eventFilter: (event) => jobId === null || event.job_id === jobId,
  });
}
