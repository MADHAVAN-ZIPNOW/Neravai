import { useSearchParams } from 'react-router-dom';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatDateTime, formatDuration, formatTime } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { OutcomeBanner } from '../components/outcome-banner';
import { RollbackBadge } from '../components/rollback-badge';
import { StageStepper } from '../components/stage-stepper';
import { useStages } from '../hooks/use-stages';
import { ingestionApi } from '../services/ingestion-api';
import type { JobDetail } from '../services/ingestion-types';

function JobDetailPanel({ jobId, stages }: { jobId: number; stages: string[] }) {
  const detail = useLiveData(() => ingestionApi.job(jobId), [jobId]);
  if (detail.loading && !detail.data) return <LoadingView />;
  if (detail.error && !detail.data) return <ErrorView message={detail.error} onRetry={detail.reload} />;
  if (!detail.data) return null;
  const job: JobDetail = detail.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="break-words font-semibold">{job.file_name}</h3>
        <span className="flex flex-wrap items-center gap-2">
          <StatusBadge status={job.status} />
          <RollbackBadge job={job} showNotNeeded />
        </span>
      </div>
      <OutcomeBanner job={job} />
      <StageStepper stages={stages} currentStage={job.current_stage} jobStatus={job.status} events={job.events} />

      <section>
        <h3 className="mb-2 font-semibold">Stage history</h3>
        {job.events.length === 0 ? (
          <EmptyView title="No events recorded yet" />
        ) : (
          <Table label="Stage history">
            <thead>
              <tr>
                <Th>Time</Th>
                <Th>Stage</Th>
                <Th>Status</Th>
                <Th>Duration</Th>
                <Th>Message</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {job.events.map((event, index) => (
                <tr key={`${event.stage}-${event.created_at}-${index}`}>
                  <Td className="whitespace-nowrap">{formatTime(event.created_at)}</Td>
                  <Td>{event.stage}</Td>
                  <Td>
                    <StatusBadge status={event.status} />
                  </Td>
                  <Td className="whitespace-nowrap">{formatDuration(event.duration_ms)}</Td>
                  <Td className="max-w-xs break-words">{event.message ?? '—'}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </section>

      {job.errors.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold text-red-700">Errors</h3>
          <Table label="Errors">
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Stage</Th>
                <Th>Page</Th>
                <Th>Type</Th>
                <Th>Message</Th>
                <Th>Retries</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {job.errors.map((error, index) => (
                <tr key={`${error.stage}-${error.created_at}-${index}`}>
                  <Td className="whitespace-nowrap">{formatDateTime(error.created_at)}</Td>
                  <Td>{error.stage}</Td>
                  <Td>{error.page_number ?? '—'}</Td>
                  <Td>{error.error_type}</Td>
                  <Td className="max-w-xs whitespace-pre-wrap break-words">{error.message}</Td>
                  <Td>{error.retry_count}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </section>
      )}
    </div>
  );
}

export function PipelinePage() {
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get('job')) || null;
  const { stages, error: stagesError } = useStages();
  const jobs = useLiveData(() => ingestionApi.jobs({ limit: 25 }), []);

  return (
    <>
      <PageHeader title="Pipeline View" subtitle="Where every document is right now, and how it got there." />
      {stagesError && <ErrorView message={stagesError} />}
      {!stages && !stagesError && <LoadingView />}
      {stages && (
        <div className="grid gap-6 xl:grid-cols-2">
          <Card title="Jobs">
            {jobs.loading && !jobs.data && <LoadingView />}
            {jobs.error && !jobs.data && <ErrorView message={jobs.error} onRetry={jobs.reload} />}
            {jobs.data && jobs.data.items.length === 0 && <EmptyView title="No jobs yet" hint="Drop files into the incoming folder or use Upload." />}
            {jobs.data && jobs.data.items.length > 0 && (
              <ul className="space-y-2">
                {jobs.data.items.map((job) => (
                  <li key={job.id}>
                    <button
                      type="button"
                      aria-pressed={selected === job.id}
                      onClick={() => setParams({ job: String(job.id) })}
                      className={`w-full rounded-md border p-3 text-left ${selected === job.id ? 'border-blue-600 bg-blue-50' : 'border-slate-200 hover:bg-slate-50'}`}
                    >
                      <span className="flex flex-wrap items-center justify-between gap-2">
                        <span className="min-w-0 break-words text-sm font-medium">{job.file_name}</span>
                        <span className="flex flex-wrap items-center gap-1">
                          <StatusBadge status={job.status} />
                          {(job.rollback_status !== 'NOT_NEEDED' || job.warnings.length > 0) && <RollbackBadge job={job} />}
                        </span>
                      </span>
                      <span className="mt-2 block">
                        <StageStepper compact stages={stages} currentStage={job.current_stage} jobStatus={job.status} />
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Job detail">
            {selected === null ? (
              <EmptyView title="Select a job" hint="Pick a job on the left to see its stages, timings and errors." />
            ) : (
              <JobDetailPanel jobId={selected} stages={stages} />
            )}
          </Card>
        </div>
      )}
    </>
  );
}
