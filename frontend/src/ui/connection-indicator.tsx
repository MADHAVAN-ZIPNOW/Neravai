import { useLiveEvents } from '../hooks/live-events';

const STATES = {
  live: { dot: 'bg-green-500', text: 'Live' },
  connecting: { dot: 'bg-amber-500', text: 'Connecting…' },
  offline: { dot: 'bg-red-500', text: 'Offline — refreshing every 5s' },
} as const;

export function ConnectionIndicator() {
  const { status } = useLiveEvents();
  const { dot, text } = STATES[status];
  return (
    <span role="status" className="inline-flex items-center gap-2 text-sm text-slate-700">
      <span className={`h-2.5 w-2.5 rounded-full ${dot}`} aria-hidden="true" />
      {text}
    </span>
  );
}
