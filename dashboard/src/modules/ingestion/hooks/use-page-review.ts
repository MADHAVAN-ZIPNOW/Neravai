import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { errorMessage } from '../../../lib/api-client';
import { ingestionApi } from '../services/ingestion-api';
import type { ReocrDpi, ReviewAction } from '../services/ingestion-types';

export interface ReviewTarget {
  action: ReviewAction;
  documentId: number;
  page: number;
  fileName: string;
  dpi?: ReocrDpi;
}

/** Runs a confirmed review action, then follows the new job live in the pipeline view. */
export function usePageReview() {
  const navigate = useNavigate();
  const [pending, setPending] = useState<ReviewTarget | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      const result = await ingestionApi.reviewPage(pending.documentId, pending.page, pending.action, pending.dpi);
      setBusy(false);
      setPending(null);
      navigate(`/pipeline?job=${result.job_id}`);
    } catch (caught) {
      setError(errorMessage(caught));
      setBusy(false);
      setPending(null);
    }
  }

  return {
    pending,
    busy,
    error,
    request: (target: ReviewTarget) => {
      setError(null);
      setPending(target);
    },
    confirm,
    cancel: () => setPending(null),
    dismissError: () => setError(null),
  };
}
