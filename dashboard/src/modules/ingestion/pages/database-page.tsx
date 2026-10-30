import { useLiveData } from '../../../hooks/use-live-data';
import { formatBytes, formatNumber } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';

export function DatabasePage() {
  const database = useLiveData(ingestionApi.database, []);
  const data = database.data;

  return (
    <>
      <PageHeader title="Database Health" subtitle="PostgreSQL + pgvector storage and index status." />
      {database.loading && !data && <LoadingView />}
      {database.error && !data && <ErrorView message={database.error} onRetry={database.reload} />}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <StatCard label="Total chunks" value={formatNumber(data.chunks)} />
            <StatCard label="Total vectors" value={formatNumber(data.vectors)} tone={data.vectors === data.chunks ? 'good' : 'warn'} />
            <StatCard label="Database size" value={formatBytes(data.db_size_bytes)} />
            <StatCard label="Vector index size" value={formatBytes(data.index.size_bytes)} />
          </div>
          <Card title="pgvector index and embedding model" className="mt-6">
            <dl className="grid gap-4 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-slate-600">Index</dt>
                <dd className="mt-1 break-words font-medium">{data.index.name}</dd>
              </div>
              <div>
                <dt className="text-slate-600">Index status</dt>
                <dd className="mt-1">
                  <StatusBadge status={data.index.valid ? 'ok' : 'down'} />
                </dd>
              </div>
              <div>
                <dt className="text-slate-600">Embedding model</dt>
                <dd className="mt-1 break-words font-medium">{data.embedding_model}</dd>
              </div>
              <div>
                <dt className="text-slate-600">Model version</dt>
                <dd className="mt-1 break-words font-medium">{data.embedding_model_version}</dd>
              </div>
            </dl>
          </Card>
        </>
      )}
    </>
  );
}
