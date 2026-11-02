import { useState } from 'react';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatDateTime, formatDuration, formatTime } from '../../../lib/format';
import { PagedList } from '../../../ui/paged-list';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { StatusBadge } from '../../../ui/status-badge';
import { SubTabs } from '../../../ui/sub-tabs';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { JobError, JobEvent } from '../services/ingestion-types';
import { OutcomeBanner } from './outcome-banner';
import { RollbackBadge } from './rollback-badge';
import { StageStepper } from './stage-stepper';

type Tab = 'history' | 'errors' | 'warnings';

const EVENT_COLUMNS: Column<JobEvent>[] = [
  { header: 'Time', cell: (event) => formatTime(event.created_at), className: 'whitespace-nowrap' },
  { header: 'Stage', cell: (event) => event.stage, clamp: true, width: 'w-40' },
  { header: 'Status', cell: (event) => <StatusBadge status={event.status} /> },
  { header: 'Duration', cell: (event) => formatDuration(event.duration_ms), className: 'whitespace-nowrap' },
  { header: 'Message', cell: (event) => <span title={event.message ?? undefined}>{event.message ?? '—'}</span>, clamp: true, width: 'w-64' },
];

const ERROR_COLUMNS: Column<JobError>[] = [
  { header: 'When', cell: (error) => formatDateTime(error.created_at), className: 'whitespace-nowrap' },
  { header: 'Stage', cell: (error) => error.stage, clamp: true, width: 'w-32' },
  { header: 'Page', cell: (error) => error.page_number ?? '—' },
  { header: 'Type', cell: (error) => error.error_type, clamp: true, width: 'w-32' },
  { header: 'Message', cell: (error) => <span title={error.message}>{error.message}</span>, clamp: true, width: 'w-64' },
  { header: 'Retries', cell: (error) => error.retry_count },
];

interface JobDetailPanelProps {
  jobId: number;
  stages: string[];
}

export function JobDetailPanel({ jobId, stages }: JobDetailPanelProps) {
  const detail = useLiveData(() => ingestionApi.job(jobId), [jobId]);
  const [tab, setTab] = useState<Tab>('history');
  if (detail.loading && !detail.data) return <LoadingView />;
  if (detail.error && !detail.data) return <ErrorView message={detail.error} onRetry={detail.reload} />;
  if (!detail.data) return null;
  const job = detail.data;

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
        <h3 className="min-w-0 truncate font-semibold" title={job.file_name}>
          {job.file_name}
        </h3>
        <span className="flex flex-wrap items-center gap-2">
          <StatusBadge status={job.status} />
          <RollbackBadge job={job} showNotNeeded />
        </span>
      </div>
      <OutcomeBanner job={job} />
      <StageStepper stages={stages} currentStage={job.current_stage} jobStatus={job.status} events={job.events} />
      <SubTabs
        label="Job sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'history', label: 'Stage history', color: 'violet', count: job.events.length },
          { id: 'errors', label: 'Errors', color: 'rose', count: job.errors.length },
          { id: 'warnings', label: 'Warnings', color: 'orange', count: job.warnings.length },
        ]}
      />
      <div className="min-h-0 flex-1">
        {tab === 'history' && (
          <PagedTable
            label="Stage history"
            columns={EVENT_COLUMNS}
            rows={job.events}
            rowKey={(event) => `${event.stage}-${event.created_at}-${event.status}`}
            empty={<EmptyView title="No events recorded yet" />}
          />
        )}
        {tab === 'errors' && (
          <PagedTable
            label="Errors"
            columns={ERROR_COLUMNS}
            rows={job.errors}
            rowKey={(error) => `${error.stage}-${error.created_at}-${error.page_number}`}
            empty={<EmptyView title="No errors" />}
          />
        )}
        {tab === 'warnings' && (
          <PagedList
            items={job.warnings}
            itemHeight={48}
            rowKey={(warning) => warning}
            empty={<EmptyView title="No warnings" />}
            renderItem={(warning) => (
              <p className="flex h-full items-center text-sm text-amber-900">
                <span className="line-clamp-2 break-words" title={warning}>
                  {warning}
                </span>
              </p>
            )}
          />
        )}
      </div>
    </div>
  );
}
