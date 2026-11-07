import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useLiveData } from '../../../hooks/use-live-data';
import { Card } from '../../../ui/card';
import { SubTabs } from '../../../ui/sub-tabs';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { CompareTab } from '../components/compare-tab';
import { DocumentStatus } from '../components/document-status';
import { JobsTab } from '../components/jobs-tab';
import { PagesTab } from '../components/pages-tab';
import { SummaryTab } from '../components/summary-tab';
import { ValidationPanel } from '../components/validation-panel';
import { VersionsTab } from '../components/versions-panel';
import { ingestionApi } from '../services/ingestion-api';

type Tab = 'summary' | 'validation' | 'versions' | 'pages' | 'compare' | 'jobs';

export function DocumentDetailPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const [tab, setTab] = useState<Tab>('summary');
  const validId = Number.isInteger(id) && id > 0;
  const document = useLiveData(() => (validId ? ingestionApi.document(id) : Promise.reject(new Error('Invalid document id'))), [id]);

  if (document.loading && !document.data) return <LoadingView />;
  if (document.error && !document.data) return <ErrorView message={document.error} onRetry={document.reload} />;
  if (!document.data) return null;
  const doc = document.data;

  return (
    <div className="flex h-full min-h-[40rem] flex-col gap-3">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h1 className="truncate text-lg font-semibold text-slate-900" title={doc.file_name}>
            {doc.file_name}
          </h1>
          {doc.matter_name && <p className="truncate text-sm text-slate-600">{doc.matter_name}</p>}
        </div>
        <div className="flex items-center gap-3">
          <DocumentStatus doc={doc} />
          <Link to="/documents" className="inline-flex min-h-11 items-center rounded-md border border-slate-300 px-4 text-sm font-medium hover:bg-slate-100">
            Back to documents
          </Link>
        </div>
      </div>

      <SubTabs
        label="Document sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'summary', label: 'Summary', color: 'blue' },
          { id: 'validation', label: 'Validation', color: 'emerald' },
          { id: 'versions', label: 'Versions', color: 'violet', count: doc.versions.length },
          { id: 'pages', label: 'Pages', color: 'orange' },
          { id: 'compare', label: 'Chunks vs Original', color: 'cyan', count: doc.chunk_count },
          { id: 'jobs', label: 'Jobs', color: 'fuchsia' },
        ]}
      />

      <div className="min-h-0 flex-1">
        <Card fill>
          {tab === 'summary' && <SummaryTab doc={doc} />}
          {tab === 'validation' && <ValidationPanel documentId={id} jobId={doc.latest_job?.id ?? null} />}
          {tab === 'versions' && <VersionsTab versions={doc.versions} />}
          {tab === 'pages' && <PagesTab id={id} />}
          {tab === 'compare' && <CompareTab doc={doc} />}
          {tab === 'jobs' && <JobsTab id={id} />}
        </Card>
      </div>
    </div>
  );
}
