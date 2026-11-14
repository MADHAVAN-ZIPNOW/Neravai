import { useLiveData } from '../../../hooks/use-live-data';
import { formatDateTime, formatNumber } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { QueueMetrics } from '../services/ingestion-types';

type QueueRow = QueueMetrics['queues'][number];
type WorkerRow = QueueMetrics['workers'][number];

const QUEUE_COLUMNS: Column<QueueRow>[] = [
  { header: 'Queue', cell: (queue) => <span title={queue.name} className="font-medium">{queue.name}</span>, clamp: true, width: 'w-56' },
  { header: 'Ready', cell: (queue) => formatNumber(queue.messages_ready) },
  { header: 'In progress', cell: (queue) => formatNumber(queue.messages_unacked) },
];

const WORKER_COLUMNS: Column<WorkerRow>[] = [
  { header: 'Worker', cell: (worker) => <span title={worker.name} className="font-medium">{worker.name}</span>, clamp: true, width: 'w-56' },
  { header: 'Status', cell: (worker) => <StatusBadge status={worker.status} /> },
  { header: 'Last seen', cell: (worker) => formatDateTime(worker.last_seen), className: 'whitespace-nowrap' },
];

export function QueuePage() {
  const queue = useLiveData(ingestionApi.queue, []);
  const data = queue.data;
  const pending = data?.queues.reduce((sum, item) => sum + item.messages_ready, 0) ?? 0;
  const active = data?.queues.reduce((sum, item) => sum + item.messages_unacked, 0) ?? 0;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <PageHeader title="Queue Health" subtitle="RabbitMQ queues and worker status." />
      {queue.loading && !data && <LoadingView />}
      {queue.error && !data && <ErrorView message={queue.error} onRetry={queue.reload} />}
      {data && (
        <>
          <div className="grid shrink-0 grid-cols-2 gap-3 md:grid-cols-4">
            <StatCard label="Pending jobs" value={formatNumber(pending)} />
            <StatCard label="Active jobs" value={formatNumber(active)} />
            <StatCard label="Dead-letter" value={formatNumber(data.dead_letter)} tone={data.dead_letter > 0 ? 'bad' : 'default'} />
            <StatCard label="Workers" value={formatNumber(data.workers.length)} />
          </div>
          <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
            <Card fill title="Queues">
              <PagedTable label="Queues" columns={QUEUE_COLUMNS} rows={data.queues} rowKey={(item) => item.name} empty={<EmptyView title="No queues reported" />} />
            </Card>
            <Card fill title="Workers">
              <PagedTable
                label="Workers"
                columns={WORKER_COLUMNS}
                rows={data.workers}
                rowKey={(worker) => worker.name}
                empty={<EmptyView title="No workers have reported in" hint="Start the worker containers to process documents." />}
              />
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
