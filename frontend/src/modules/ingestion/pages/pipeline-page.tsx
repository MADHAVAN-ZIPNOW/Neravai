import { useSearchParams } from 'react-router-dom';
import { useLiveData } from '../../../hooks/use-live-data';
import { Card } from '../../../ui/card';
import { PagedList } from '../../../ui/paged-list';
import { PageHeader } from '../../../ui/page-header';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { JobDetailPanel } from '../components/job-detail-panel';
import { RollbackBadge } from '../components/rollback-badge';
import { StageStepper } from '../components/stage-stepper';
import { useStages } from '../hooks/use-stages';
import { ingestionApi } from '../services/ingestion-api';
import type { JobRow } from '../services/ingestion-types';

function JobListItem({ job, stages, selected, onSelect }: { job: JobRow; stages: string[]; selected: boolean; onSelect: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={`flex h-full w-full flex-col justify-center gap-1 rounded-md border px-3 text-left ${selected ? 'border-violet-600 bg-violet-50' : 'border-transparent hover:bg-slate-50'}`}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="min-w-0 truncate text-sm font-medium" title={job.file_name}>
          {job.file_name}
        </span>
        <span className="flex shrink-0 items-center gap-1">
          <StatusBadge status={job.status} />
          {(job.rollback_status !== 'NOT_NEEDED' || job.warnings.length > 0) && <RollbackBadge job={job} />}
        </span>
      </span>
      <StageStepper compact stages={stages} currentStage={job.current_stage} jobStatus={job.status} />
    </button>
  );
}

export function PipelinePage() {
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get('job')) || null;
  const { stages, error: stagesError } = useStages();
  const jobs = useLiveData(() => ingestionApi.jobs({ limit: 100 }), []);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Pipeline View" subtitle="Where every document is right now, and how it got there." />
      {stagesError && <ErrorView message={stagesError} />}
      {!stages && !stagesError && <LoadingView />}
      {stages && (
        <div className="grid min-h-0 flex-1 gap-4 xl:grid-cols-[2fr_3fr]">
          <Card fill title="Jobs">
            {jobs.loading && !jobs.data && <LoadingView />}
            {jobs.error && !jobs.data && <ErrorView message={jobs.error} onRetry={jobs.reload} />}
            {jobs.data && (
              <PagedList
                items={jobs.data.items}
                itemHeight={72}
                rowKey={(job) => job.id}
                empty={<EmptyView title="No jobs yet" hint="Drop files into the incoming folder or use Upload." />}
                renderItem={(job) => (
                  <JobListItem job={job} stages={stages} selected={selected === job.id} onSelect={() => setParams({ job: String(job.id) })} />
                )}
              />
            )}
          </Card>
          <Card fill title="Job detail">
            {selected === null ? (
              <EmptyView title="Select a job" hint="Pick a job on the left to see its stages, timings and errors." />
            ) : (
              <JobDetailPanel jobId={selected} stages={stages} />
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
