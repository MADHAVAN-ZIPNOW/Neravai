import { useCallback, useState } from 'react';
import { useRole } from '../../../hooks/role';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { BatchPanel } from '../components/batch-panel';
import { BuildListView } from '../components/build-list';
import { BuildReview } from '../components/build-review';
import { TemplateUpdates } from '../components/template-updates';
import { UploadCard } from '../components/upload-card';
import { useBatchUpload } from '../hooks/use-batch-upload';
import { useBuilds } from '../hooks/use-builds';
import { useLimits } from '../hooks/use-limits';
import type { BuildSummary } from '../types';

export function TemplateBuilderPage() {
  const { canUpload } = useRole();
  const { data, error, loading, reload } = useBuilds();
  const limits = useLimits();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // One file: open its review at once. Many files: stay on the batch summary instead of picking one for the user.
  const handleFinished = useCallback((accepted: BuildSummary[], sentCount: number) => {
    if (sentCount === 1 && accepted.length === 1) setSelectedId(accepted[0].id);
    else setSelectedId(null);
  }, []);
  const upload = useBatchUpload({ limits: limits.data, onChanged: reload, onFinished: handleFinished });
  const hasBatch = upload.phase !== 'idle';

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Template Builder" subtitle="Turn past petitions into reusable templates. Client facts are removed automatically." />
      <TemplateUpdates />
      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="flex min-h-0 flex-col gap-4">
          <Card title="Upload petitions">
            <UploadCard
              canUpload={canUpload}
              limits={limits.data}
              limitsError={limits.error}
              onRetryLimits={limits.reload}
              upload={upload}
            />
          </Card>
          <div className="min-h-0 flex-1">
            <Card fill title={`Builds${data ? ` (${data.total})` : ''}`}>
              {loading && !data ? (
                <LoadingView />
              ) : error && !data ? (
                <ErrorView message={error} onRetry={reload} />
              ) : (
                <BuildListView builds={data?.items ?? []} selectedId={selectedId} onSelect={setSelectedId} />
              )}
            </Card>
          </div>
        </div>
        <Card
          fill
          title={selectedId === null && hasBatch ? 'Batch summary' : 'Review'}
          actions={
            selectedId !== null && hasBatch ? (
              <Button variant="secondary" onClick={() => setSelectedId(null)}>
                Batch summary
              </Button>
            ) : undefined
          }
        >
          {selectedId !== null ? (
            <BuildReview
              key={selectedId}
              buildId={selectedId}
              onChanged={reload}
              onDiscarded={() => {
                setSelectedId(null);
                reload();
              }}
            />
          ) : hasBatch ? (
            <BatchPanel upload={upload} onChanged={reload} />
          ) : (
            <p className="flex h-full items-center justify-center text-sm text-slate-600">Select a build on the left to review it.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
