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
    <span role="status" className="inline-flex items-center gap-2 text-xs font-medium text-[#605e5c]">
      <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden="true" />
      {text}
    </span>
  );
}
