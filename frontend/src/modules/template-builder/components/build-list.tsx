import { formatDateTime, formatPercent } from '../../../lib/format';
import { PagedList } from '../../../ui/paged-list';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView } from '../../../ui/view-states';
import type { BuildSummary } from '../types';

const ROW_HEIGHT = 68;

interface BuildListProps {
  builds: BuildSummary[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}

export function BuildListView({ builds, selectedId, onSelect }: BuildListProps) {
  return (
    <PagedList
      items={builds}
      itemHeight={ROW_HEIGHT}
      rowKey={(build) => build.id}
      empty={<EmptyView title="No builds yet" hint="Upload a petition (PDF or Word) to start." />}
      renderItem={(build) => (
        <button
          type="button"
          onClick={() => onSelect(build.id)}
          aria-pressed={build.id === selectedId}
          className={`flex h-full w-full flex-col justify-center gap-0.5 px-2 text-left ${build.id === selectedId ? 'bg-violet-50' : 'hover:bg-slate-50'}`}
        >
          <span className="flex items-center gap-2">
            <StatusBadge status={build.status} />
            {typeof build.batch_id === 'number' && (
              <span className="shrink-0 rounded bg-slate-100 px-1.5 text-xs text-slate-700" title={`Uploaded in batch ${build.batch_id}`}>
                Batch {build.batch_id}
              </span>
            )}
            <span className="min-w-0 truncate text-sm font-medium text-slate-900" title={build.source_name}>
              {build.source_name}
            </span>
          </span>
          <span className="truncate text-xs text-slate-600">
            Confidence {formatPercent(build.confidence)} · {build.decision ? build.decision.replace(/_/g, ' ') : 'no decision'} ·{' '}
            {formatDateTime(build.created_at)}
          </span>
        </button>
      )}
    />
  );
}
