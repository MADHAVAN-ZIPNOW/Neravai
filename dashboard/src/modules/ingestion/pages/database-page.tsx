import type { ReactNode } from 'react';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatBytes, formatNumber } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 rounded-md bg-slate-50 p-3">
      <dt className="text-xs text-slate-600">{label}</dt>
      <dd className="mt-1 line-clamp-2 break-words text-sm font-medium text-slate-900">{children}</dd>
    </div>
  );
}

export function DatabasePage() {
  const database = useLiveData(ingestionApi.database, []);
  const data = database.data;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <PageHeader title="Database Health" subtitle="PostgreSQL + pgvector storage and index status." />
      {database.loading && !data && <LoadingView />}
      {database.error && !data && <ErrorView message={database.error} onRetry={database.reload} />}
      {data && (
        <>
          <div className="grid shrink-0 grid-cols-2 gap-3 md:grid-cols-4">
            <StatCard label="Total chunks" value={formatNumber(data.chunks)} />
            <StatCard label="Total vectors" value={formatNumber(data.vectors)} tone={data.vectors === data.chunks ? 'good' : 'warn'} />
            <StatCard label="Database size" value={formatBytes(data.db_size_bytes)} />
            <StatCard label="Vector index size" value={formatBytes(data.index.size_bytes)} />
          </div>
          <Card title="pgvector index and embedding model">
            <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Index">{data.index.name}</Field>
              <Field label="Index status">
                <StatusBadge status={data.index.valid ? 'ok' : 'down'} />
              </Field>
              <Field label="Embedding model">{data.embedding_model}</Field>
              <Field label="Model version">{data.embedding_model_version}</Field>
            </dl>
          </Card>
        </>
      )}
    </div>
  );
}
