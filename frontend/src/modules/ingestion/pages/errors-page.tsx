import { useState } from 'react';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { Card } from '../../../ui/card';
import { PagedTable } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { SubTabs } from '../../../ui/sub-tabs';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { buildJobColumns } from '../components/job-columns';
import { useRowActions } from '../hooks/use-document-actions';
import { ingestionApi } from '../services/ingestion-api';

type Tab = 'failed' | 'dead';

export function ErrorsPage() {
  const failed = useLiveData(() => ingestionApi.jobs({ status: 'FAILED', limit: 200 }), []);
  const deadLetter = useLiveData(() => ingestionApi.jobs({ status: 'DEAD_LETTER', limit: 200 }), []);
  const actions = useRowActions(() => {
    failed.reload();
    deadLetter.reload();
  });
  const { isAdmin } = useRole();
  const [tab, setTab] = useState<Tab>('failed');
  const current = tab === 'failed' ? failed : deadLetter;

  const columns = buildJobColumns({
    canRetry: isAdmin,
    retryDisabled: actions.busy,
    onRetry: (job) => actions.request({ action: 'retry', id: job.id, fileName: job.file_name }),
  });

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <PageHeader title="Errors & Retries" subtitle="Jobs that failed or ran out of retries. Retry puts a job back in the queue." />
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />
      <SubTabs
        label="Error sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'failed', label: 'Failed jobs', color: 'rose', count: failed.data?.total },
          { id: 'dead', label: 'Dead-letter jobs', color: 'violet', count: deadLetter.data?.total },
        ]}
      />
      <div className="min-h-0 flex-1">
        <Card fill>
          {current.loading && !current.data && <LoadingView />}
          {current.error && !current.data && <ErrorView message={current.error} onRetry={current.reload} />}
          {current.data && (
            <PagedTable
              label={tab === 'failed' ? 'Failed jobs' : 'Dead-letter jobs'}
              columns={columns}
              rows={current.data.items}
              rowKey={(job) => job.id}
              empty={<EmptyView title={tab === 'failed' ? 'No failed jobs.' : 'No jobs in the dead-letter queue.'} />}
            />
          )}
        </Card>
      </div>
    </div>
  );
}
