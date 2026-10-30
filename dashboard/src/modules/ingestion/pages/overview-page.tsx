import { Link } from 'react-router-dom';
import { useLiveEvents } from '../../../hooks/live-events';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber, formatTime } from '../../../lib/format';
import { Card } from '../../../ui/card';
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
  const jobs = useLiveData(() => ingestionApi.jobs({ limit: 8 }), []);
  const { recentEvents } = useLiveEvents();

  return (
    <>
      <PageHeader title="Overview" subtitle="Live health of the ingestion pipeline." />

      {metrics.loading && !metrics.data && <LoadingView />}
      {metrics.error && !metrics.data && <ErrorView message={metrics.error} onRetry={metrics.reload} />}
      {metrics.data && (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-5">
          {statCards(metrics.data).map((card) => (
            <StatCard key={card.label} label={card.label} value={formatNumber(card.value)} tone={card.tone} />
          ))}
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Recent jobs" actions={<Link to="/pipeline" className="text-sm font-medium text-blue-700 underline">Pipeline view</Link>}>
          {jobs.loading && !jobs.data && <LoadingView />}
          {jobs.error && !jobs.data && <ErrorView message={jobs.error} onRetry={jobs.reload} />}
          {jobs.data && jobs.data.items.length === 0 && <EmptyView title="No jobs yet" hint="Drop files into the incoming folder or use Upload." />}
          {jobs.data && jobs.data.items.length > 0 && (
            <ul className="divide-y divide-slate-100">
              {jobs.data.items.map((job) => (
                <li key={job.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <Link to={`/pipeline?job=${job.id}`} className="min-w-0 break-words font-medium text-blue-700 underline">
                    {job.file_name}
                  </Link>
                  <StatusBadge status={job.status} />
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Live activity">
          {recentEvents.length === 0 ? (
            <EmptyView title="Waiting for activity" hint="Pipeline events appear here as they happen." />
          ) : (
            <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
              {recentEvents.map((event, index) => (
                <li key={`${event.job_id}-${event.created_at}-${index}`} className="py-2 text-sm">
                  <span className="text-slate-500">{formatTime(event.created_at)}</span>{' '}
                  <span className="break-words font-medium">{event.file_name}</span>{' '}
                  <StatusBadge status={event.stage} />
                  {event.message && <span className="block break-words text-slate-600">{event.message}</span>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
