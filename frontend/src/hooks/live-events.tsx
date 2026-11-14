import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { startEventStream, type ConnectionStatus, type LiveEvent } from '../lib/event-stream';

const MAX_RECENT_EVENTS = 30;

interface LiveEventsValue {
  status: ConnectionStatus;
  /** Increments on every received event; hooks watch it to refetch. */
  tick: number;
  recentEvents: LiveEvent[];
}

const LiveEventsContext = createContext<LiveEventsValue>({
  status: 'connecting',
  tick: 0,
  recentEvents: [],
});

/** Owns the single shared SSE connection for the whole dashboard. */
export function LiveEventsProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<ConnectionStatus>('connecting');
  const [tick, setTick] = useState(0);
  const [recentEvents, setRecentEvents] = useState<LiveEvent[]>([]);

  useEffect(() => {
    return startEventStream({
      onStatus: setStatus,
      onEvent: (event) => {
        setTick((value) => value + 1);
        setRecentEvents((events) => [event, ...events].slice(0, MAX_RECENT_EVENTS));
      },
    });
  }, []);

  const value = useMemo(() => ({ status, tick, recentEvents }), [status, tick, recentEvents]);
  return <LiveEventsContext.Provider value={value}>{children}</LiveEventsContext.Provider>;
}

export function useLiveEvents(): LiveEventsValue {
  return useContext(LiveEventsContext);
}
