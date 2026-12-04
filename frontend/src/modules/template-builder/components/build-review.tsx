import { useState } from 'react';
import { SubTabs } from '../../../ui/sub-tabs';
import { StatusBadge } from '../../../ui/status-badge';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { useBuildDetail } from '../hooks/use-builds';
import { ChecksTab } from './checks-tab';
import { FactsTab } from './facts-tab';
import { PagePreview } from './page-preview';
import { PendingView } from './pending-view';
import { SaveTab } from './save-tab';
import { SummaryTab } from './summary-tab';
import { TemplateTab } from './template-tab';

type TabId = 'preview' | 'summary' | 'template' | 'facts' | 'checks' | 'save';

interface BuildReviewProps {
  buildId: string;
  onChanged: () => void;
  onDiscarded: () => void;
}

export function BuildReview({ buildId, onChanged, onDiscarded }: BuildReviewProps) {
  const [tab, setTab] = useState<TabId>('preview');
  const { data: build, error, loading, reload } = useBuildDetail(buildId);

  if (loading && !build) return <LoadingView />;
  if (error && !build) return <ErrorView message={error} onRetry={reload} />;
  if (!build) return null;

  const report = build.report;
  const refresh = () => {
    reload();
    onChanged();
  };
  const hasReport = Boolean(report && report.checks && report.match);

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex shrink-0 items-center gap-2">
        <StatusBadge status={build.status} />
        <p className="min-w-0 truncate text-sm font-semibold text-slate-900" title={build.source_name}>{build.source_name}</p>
      </div>
      {build.error_message && (
        <p role="alert" className="line-clamp-2 shrink-0 break-words text-sm text-red-700" title={build.error_message}>
          {build.error_message}
        </p>
      )}
      <SubTabs<TabId>
        label="Build review"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'preview', label: 'Page view', color: 'emerald' },
          { id: 'summary', label: 'Summary', color: 'blue' },
          { id: 'template', label: 'Sections', color: 'cyan', count: build.sections.length },
          { id: 'facts', label: 'Facts removed', color: 'orange', count: report?.removed_facts?.length },
          { id: 'checks', label: 'Checks', color: 'rose', count: report?.checks ? report.checks.length + (report.flags?.length ?? 0) : undefined },
          { id: 'save', label: 'Save', color: 'violet' },
        ]}
      />
      <div className="min-h-0 flex-1 overflow-hidden">
        {!hasReport ? (
          <PendingView build={build} onChanged={refresh} onDiscarded={onDiscarded} />
        ) : (
          <>
            {tab === 'preview' && <PagePreview sections={build.sections} fields={build.fields} />}
            {tab === 'summary' && <SummaryTab build={build} />}
            {tab === 'template' && <TemplateTab sections={build.sections} buildId={build.id} editable={build.status === 'ready_for_review'} onChanged={refresh} />}
            {tab === 'facts' && <FactsTab facts={report.removed_facts} />}
            {tab === 'checks' && <ChecksTab checks={report.checks} flags={report.flags} />}
            {tab === 'save' && <SaveTab build={build} onChanged={refresh} onDiscarded={onDiscarded} />}
          </>
        )}
      </div>
    </div>
  );
}
