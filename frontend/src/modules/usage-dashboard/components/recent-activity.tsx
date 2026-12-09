import { useEffect, useState } from 'react';
import { historyApi } from '../../assistant/services/history-api';
import { NO_QUERY, type ConversationSummary, type TurnKind } from '../../assistant/history-types';

const KIND: Record<TurnKind, { icon: string; label: string; chip: string }> = {
  chat: { icon: '💬', label: 'Question asked', chip: 'bg-[#deecf9]' },
  ask: { icon: '📁', label: 'Document answer', chip: 'bg-[#fdf0e6]' },
  draft: { icon: '📄', label: 'Petition drafted', chip: 'bg-[#dff6dd]' },
};

function ago(iso: string): string {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 60) return `${minutes || 1} min ago`;
  if (minutes < 1440) return `${Math.round(minutes / 60)} hours ago`;
  return `${Math.round(minutes / 1440)} days ago`;
}

/** The latest saved conversations. */
export function RecentActivity() {
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  useEffect(() => {
    historyApi.list(NO_QUERY).then((r) => setItems(r.items.slice(0, 5))).catch(() => setItems([]));
  }, []);
  if (!items) return <p className="text-sm text-[#616161]">Loading…</p>;
  if (!items.length) return <p className="text-sm text-[#616161]">No conversations yet.</p>;
  return (
    <ul className="space-y-3">
      {items.map((item) => {
        const kind = KIND[item.kinds[0]] ?? KIND.chat;
        return (
          <li key={item.id} className="flex items-center gap-3">
            <span aria-hidden="true" className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${kind.chip}`}>{kind.icon}</span>
            <div className="min-w-0">
              <p className="text-sm font-medium text-[#242424]">{kind.label}</p>
              <p className="truncate text-xs text-[#616161]">“{item.title}”</p>
              <p className="text-xs text-[#8a8886]">{ago(item.updatedAt)}</p>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
