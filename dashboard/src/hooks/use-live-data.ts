import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '../lib/api-client';
import type { LiveEvent } from '../lib/event-stream';
import { useLiveEvents } from './live-events';

const REFETCH_DEBOUNCE_MS = 400;
const POLL_INTERVAL_MS = 5000;

export interface LiveDataOptions {
  /** Return false to ignore a live event (e.g. it belongs to another job). */
  eventFilter?: (event: LiveEvent) => boolean;
}

export interface LiveData<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Loads data, refetches (debounced) whenever a live event arrives, and polls every 5s
 * while the event stream is not connected.
 */
export function useLiveData<T>(
  fetcher: () => Promise<T>,
  deps: readonly unknown[],
  options: LiveDataOptions = {},
): LiveData<T> {
  const { status, tick, recentEvents } = useLiveEvents();
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const filterRef = useRef(options.eventFilter);
  filterRef.current = options.eventFilter;
  const latestEventRef = useRef(recentEvents[0]);
  latestEventRef.current = recentEvents[0];
  const requestId = useRef(0);
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    requestId.current += 1;
    const id = requestId.current;
    try {
      const result = await fetcherRef.current();
      if (id !== requestId.current) return;
      setData(result);
      setError(null);
    } catch (caught) {
      if (id === requestId.current) setError(errorMessage(caught));
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    void load();
    return () => {
      requestId.current += 1;
    };
  }, [load, ...deps]);

  useEffect(() => {
    if (tick === 0) return undefined;
    const latest = latestEventRef.current;
    if (filterRef.current && latest && !filterRef.current(latest)) return undefined;
    const timer = setTimeout(() => void load(), REFETCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [tick, load]);

  useEffect(() => {
    if (status === 'live') return undefined;
    const timer = setInterval(() => void load(), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [status, load]);

  return { data, error, loading, reload: () => void load() };
}
