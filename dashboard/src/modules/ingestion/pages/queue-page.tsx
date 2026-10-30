import { useLiveData } from '../../../hooks/use-live-data';
import { formatDateTime, formatNumber } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';

export function QueuePage() {
  const queue = useLiveData(ingestionApi.queue, []);
  const data = queue.data;
  const pending = data?.queues.reduce((sum, item) => sum + item.messages_ready, 0) ?? 0;
  const active = data?.queues.reduce((sum, item) => sum + item.messages_unacked, 0) ?? 0;

  return (
    <>
      <PageHeader title="Queue Health" subtitle="RabbitMQ queues and worker status." />
      {queue.loading && !data && <LoadingView />}
      {queue.error && !data && <ErrorView message={queue.error} onRetry={queue.reload} />}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <StatCard label="Pending jobs" value={formatNumber(pending)} />
            <StatCard label="Active jobs" value={formatNumber(active)} />
            <StatCard label="Dead-letter" value={formatNumber(data.dead_letter)} tone={data.dead_letter > 0 ? 'bad' : 'default'} />
            <StatCard label="Workers" value={formatNumber(data.workers.length)} />
          </div>

          <Card title="Queues" className="mt-6">
            {data.queues.length === 0 ? (
              <EmptyView title="No queues reported" />
            ) : (
              <Table label="Queues">
                <thead>
                  <tr>
                    <Th>Queue</Th>
                    <Th>Ready</Th>
                    <Th>In progress</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.queues.map((item) => (
                    <tr key={item.name}>
                      <Td className="break-words font-medium">{item.name}</Td>
                      <Td>{formatNumber(item.messages_ready)}</Td>
                      <Td>{formatNumber(item.messages_unacked)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>

          <Card title="Workers" className="mt-6">
            {data.workers.length === 0 ? (
              <EmptyView title="No workers have reported in" hint="Start the worker containers to process documents." />
            ) : (
              <Table label="Workers">
                <thead>
                  <tr>
                    <Th>Worker</Th>
                    <Th>Status</Th>
                    <Th>Last seen</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.workers.map((worker) => (
                    <tr key={worker.name}>
                      <Td className="break-words font-medium">{worker.name}</Td>
                      <Td>
                        <StatusBadge status={worker.status} />
                      </Td>
                      <Td>{formatDateTime(worker.last_seen)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
        </>
      )}
    </>
  );
}
