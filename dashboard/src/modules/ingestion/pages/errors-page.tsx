import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { JobListTable } from '../components/job-list-table';
import { useRowActions } from '../hooks/use-document-actions';
import { ingestionApi } from '../services/ingestion-api';

export function ErrorsPage() {
  const failed = useLiveData(() => ingestionApi.jobs({ status: 'FAILED', limit: 100 }), []);
  const deadLetter = useLiveData(() => ingestionApi.jobs({ status: 'DEAD_LETTER', limit: 100 }), []);
  const actions = useRowActions(() => {
    failed.reload();
    deadLetter.reload();
  });

  const { isAdmin } = useRole();

  const sections = [
    { title: 'Failed jobs', data: failed, empty: 'No failed jobs.' },
    { title: 'Dead-letter jobs', data: deadLetter, empty: 'No jobs in the dead-letter queue.' },
  ];

  return (
    <>
      <PageHeader title="Errors & Retries" subtitle="Jobs that failed or ran out of retries. Retry puts a job back in the queue." />
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />
      <div className="space-y-6">
        {sections.map(({ title, data, empty }) => (
          <Card key={title} title={`${title}${data.data ? ` (${data.data.total})` : ''}`}>
            {data.loading && !data.data && <LoadingView />}
            {data.error && !data.data && <ErrorView message={data.error} onRetry={data.reload} />}
            {data.data && data.data.items.length === 0 && <EmptyView title={empty} />}
            {data.data && data.data.items.length > 0 && (
              <JobListTable
                label={title}
                jobs={data.data.items}
                canRetry={isAdmin}
                retryDisabled={actions.busy}
                onRetry={(job) => actions.request({ action: 'retry', id: job.id, fileName: job.file_name })}
              />
            )}
          </Card>
        ))}
      </div>
    </>
  );
}
