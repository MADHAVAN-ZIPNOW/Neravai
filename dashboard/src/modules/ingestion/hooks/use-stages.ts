import { useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { ingestionApi } from '../services/ingestion-api';

/** Ordered pipeline stage names; they never change while the app is open, so fetch once. */
export function useStages() {
  const [stages, setStages] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    ingestionApi
      .stages()
      .then((result) => {
        if (!cancelled) setStages(result);
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(errorMessage(caught));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { stages, error };
}
