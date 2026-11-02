import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { PagedTable } from '../../../ui/paged-table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { useRowActions } from '../hooks/use-document-actions';
import { ingestionApi } from '../services/ingestion-api';
import { ActionNotice } from './action-notice';
import { buildJobColumns } from './job-columns';

export function JobsTab({ id }: { id: number }) {
  const jobs = useLiveData(() => ingestionApi.documentJobs(id), [id]);
  const actions = useRowActions(jobs.reload);
  const { isAdmin } = useRole();
  if (jobs.loading && !jobs.data) return <LoadingView />;
  if (jobs.error && !jobs.data) return <ErrorView message={jobs.error} onRetry={jobs.reload} />;

  const columns = buildJobColumns({
    canRetry: isAdmin,
    retryDisabled: actions.busy,
    onRetry: (job) => actions.request({ action: 'retry', id: job.id, fileName: job.file_name }),
  });
  return (
    <div className="flex h-full min-h-0 flex-col">
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />
      <div className="min-h-0 flex-1">
        <PagedTable
          label="Jobs"
          columns={columns}
          rows={jobs.data?.items ?? []}
          rowKey={(job) => job.id}
          empty={<EmptyView title="No jobs for this document" />}
        />
      </div>
    </div>
  );
}
