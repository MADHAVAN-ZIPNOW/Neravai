import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber, formatPercent } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { SubTabs } from '../../../ui/sub-tabs';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ReasonCell } from '../components/reason-cell';
import { ReviewQueue } from '../components/review-queue';
import { ingestionApi } from '../services/ingestion-api';
import type { OcrPage } from '../services/ingestion-types';

type Tab = 'review' | 'low' | 'failed';

const PAGE_COLUMNS: Column<OcrPage>[] = [
  {
    header: 'Document',
    cell: (page) => (
      <Link to={`/documents/${page.document_id}`} title={page.file_name} className="font-medium text-blue-700 underline">
        {page.file_name}
      </Link>
    ),
    clamp: true,
    width: 'w-72',
  },
  { header: 'Page', cell: (page) => page.page_number },
  { header: 'Confidence', cell: (page) => formatPercent(page.ocr_confidence) },
  { header: 'Status', cell: (page) => <StatusBadge status={page.ocr_status} /> },
  { header: 'Why, and what to do', cell: (page) => <ReasonCell reason={page.review_reason} />, width: 'w-96' },
];

export function OcrQualityPage() {
  const ocr = useLiveData(ingestionApi.ocr, []);
  const { isAdmin } = useRole();
  const [tab, setTab] = useState<Tab>('review');
  const data = ocr.data;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <PageHeader title="OCR Quality & Review" subtitle="85%+ accepted, 70–84% flagged, below 70% retried. Pages that need a decision are in the review queue." />
      {ocr.loading && !data && <LoadingView />}
      {ocr.error && !data && <ErrorView message={ocr.error} onRetry={ocr.reload} />}
      {data && (
        <>
          <div className="grid shrink-0 grid-cols-2 gap-3 md:grid-cols-4">
            <StatCard label="Pages OCR'd" value={formatNumber(data.pages_ocr)} />
            <StatCard label="Average confidence" value={formatPercent(data.avg_confidence)} />
            <StatCard label="Failed pages" value={formatNumber(data.failed.length)} tone={data.failed.length > 0 ? 'bad' : 'default'} />
            <StatCard label="Needs review" value={formatNumber(data.needs_review.length)} tone={data.needs_review.length > 0 ? 'warn' : 'default'} />
          </div>
          <SubTabs
            label="OCR sections"
            value={tab}
            onChange={setTab}
            tabs={[
              { id: 'review', label: 'Review queue', color: 'orange', count: data.needs_review.length },
              { id: 'low', label: 'Low confidence', color: 'violet', count: data.low_confidence.length },
              { id: 'failed', label: 'Failed OCR', color: 'rose', count: data.failed.length },
            ]}
          />
          <div className="min-h-0 flex-1">
            <Card fill>
              {tab === 'review' && <ReviewQueue pages={data.needs_review} isAdmin={isAdmin} />}
              {tab === 'low' && (
                <PagedTable
                  label="Low-confidence pages"
                  columns={PAGE_COLUMNS}
                  rows={data.low_confidence}
                  rowKey={(page) => `${page.document_id}-${page.page_number}`}
                  empty={<EmptyView title="No low-confidence pages" />}
                />
              )}
              {tab === 'failed' && (
                <PagedTable
                  label="Failed OCR pages"
                  columns={PAGE_COLUMNS}
                  rows={data.failed}
                  rowKey={(page) => `${page.document_id}-${page.page_number}`}
                  empty={<EmptyView title="No OCR failures" />}
                />
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
