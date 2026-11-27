import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { fetchUsageDashboard } from '../services/usage-service';
import type { DashboardQuery, UsageDashboardData } from '../types';

export function useUsageDashboard(query: DashboardQuery) {
  const [data, setData] = useState<UsageDashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchUsageDashboard(query)
      .then((result) => !cancelled && setData(result))
      .catch((caught) => !cancelled && setError(errorMessage(caught)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [query.range, query.from, query.to, query.feature, attempt]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);
  return { data, error, loading, reload };
}
