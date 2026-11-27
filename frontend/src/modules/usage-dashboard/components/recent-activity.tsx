import type { ActivityType, RecentActivityItem } from '../types';

const ICON: Record<ActivityType, { icon: string; chip: string }> = {
  question: { icon: '💬', chip: 'bg-violet-100' },
  petition: { icon: '📄', chip: 'bg-blue-100' },
  voice: { icon: '🎙️', chip: 'bg-emerald-100' },
  document: { icon: '📁', chip: 'bg-orange-100' },
};

export function timeAgo(iso: string, now = Date.now()): string {
  const minutes = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60_000));
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? '' : 's'} ago`;
}

export function RecentActivity({ items }: { items: RecentActivityItem[] }) {
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((item) => (
        <li key={item.id} className="flex items-center gap-3 py-2.5 text-sm">
          <span aria-hidden="true" className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${ICON[item.type].chip}`}>
            {ICON[item.type].icon}
          </span>
          <span className="min-w-0 flex-1 truncate text-slate-800" title={item.text}>
            {item.text}
          </span>
          <span className="shrink-0 text-xs text-slate-500">{timeAgo(item.at)}</span>
        </li>
      ))}
    </ul>
  );
}
