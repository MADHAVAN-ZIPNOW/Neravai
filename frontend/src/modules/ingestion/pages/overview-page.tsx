import { Link } from 'react-router-dom';
import { useLiveEvents } from '../../../hooks/live-events';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber, formatTime } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PagedList } from '../../../ui/paged-list';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { OverviewMetrics } from '../services/ingestion-types';

type Tone = 'default' | 'good' | 'warn' | 'bad';

function statCards(metrics: OverviewMetrics): { label: string; value: number; tone: Tone }[] {
  return [
    { label: 'Total documents', value: metrics.documents_total, tone: 'default' },
    { label: 'Completed', value: metrics.completed, tone: 'good' },
    { label: 'Processing', value: metrics.processing, tone: 'default' },
    { label: 'Failed', value: metrics.failed, tone: metrics.failed > 0 ? 'bad' : 'default' },
    { label: 'Needs review', value: metrics.needs_review, tone: metrics.needs_review > 0 ? 'warn' : 'default' },
    { label: 'Total pages', value: metrics.pages_total, tone: 'default' },
    { label: 'Total chunks', value: metrics.chunks_total, tone: 'default' },
    { label: 'Total vectors', value: metrics.vectors_total, tone: 'default' },
    { label: 'Queue depth', value: metrics.queue_depth, tone: 'default' },
    { label: 'Dead-letter', value: metrics.dead_letter, tone: metrics.dead_letter > 0 ? 'bad' : 'default' },
  ];
}

export function OverviewPage() {
  const metrics = useLiveData(ingestionApi.overview, []);
  const jobs = useLiveData(() => ingestionApi.jobs({ limit: 50 }), []);
  const { recentEvents } = useLiveEvents();

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Overview" subtitle="Live health of the ingestion pipeline." />

      <div className="shrink-0">
        {metrics.loading && !metrics.data && <LoadingView />}
        {metrics.error && !metrics.data && <ErrorView message={metrics.error} onRetry={metrics.reload} />}
        {metrics.data && (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {statCards(metrics.data).map((card) => (
              <StatCard key={card.label} label={card.label} value={formatNumber(card.value)} tone={card.tone} />
            ))}
          </div>
        )}
      </div>

      <div className="mt-4 grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
        <Card fill title="Recent jobs" actions={<Link to="/pipeline" className="text-sm font-medium text-blue-700 underline">Pipeline view</Link>}>
          {jobs.loading && !jobs.data && <LoadingView />}
          {jobs.error && !jobs.data && <ErrorView message={jobs.error} onRetry={jobs.reload} />}
          {jobs.data && (
            <PagedList
              items={jobs.data.items}
              itemHeight={48}
              rowKey={(job) => job.id}
              empty={<EmptyView title="No jobs yet" hint="Drop files into the incoming folder or use Upload." />}
              renderItem={(job) => (
                <div className="flex h-full items-center justify-between gap-2">
                  <Link to={`/pipeline?job=${job.id}`} title={job.file_name} className="min-w-0 truncate font-medium text-blue-700 underline">
                    {job.file_name}
                  </Link>
                  <StatusBadge status={job.status} />
                </div>
              )}
            />
          )}
        </Card>

        <Card fill title="Live activity">
          <PagedList
            items={recentEvents}
            itemHeight={56}
            rowKey={(event) => `${event.job_id}-${event.created_at}-${event.stage}`}
            empty={<EmptyView title="Waiting for activity" hint="Pipeline events appear here as they happen." />}
            renderItem={(event) => (
              <div className="flex h-full flex-col justify-center text-sm">
                <p className="flex items-center gap-2">
                  <span className="shrink-0 text-slate-500">{formatTime(event.created_at)}</span>
                  <span className="min-w-0 truncate font-medium" title={event.file_name}>{event.file_name}</span>
                  <StatusBadge status={event.stage} />
                </p>
                {event.message && <p className="truncate text-slate-600" title={event.message}>{event.message}</p>}
              </div>
            )}
          />
        </Card>
      </div>
    </div>
  );
}
