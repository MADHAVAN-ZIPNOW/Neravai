import { useState } from 'react';
import { useRole } from '../../../hooks/role';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { BuildListView } from '../components/build-list';
import { BuildReview } from '../components/build-review';
import { UploadCard } from '../components/upload-card';
import { useBuilds } from '../hooks/use-builds';

export function TemplateBuilderPage() {
  const { canUpload } = useRole();
  const { data, error, loading, reload } = useBuilds();
  const [selectedId, setSelectedId] = useState<number | null>(null);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Template Builder" subtitle="Turn a past petition into a reusable template. Client facts are removed automatically." />
      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="flex min-h-0 flex-col gap-4">
          <Card title="Upload a petition">
            <UploadCard
              canUpload={canUpload}
              onUploaded={(build) => {
                setSelectedId(build.id);
                reload();
              }}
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
        <Card fill title="Review">
          {selectedId === null ? (
            <p className="flex h-full items-center justify-center text-sm text-slate-600">Select a build on the left to review it.</p>
          ) : (
            <BuildReview
              key={selectedId}
              buildId={selectedId}
              onChanged={reload}
              onDiscarded={() => {
                setSelectedId(null);
                reload();
              }}
            />
          )}
        </Card>
      </div>
    </div>
  );
}
