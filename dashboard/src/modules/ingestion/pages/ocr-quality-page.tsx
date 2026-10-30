import { Link } from 'react-router-dom';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber, formatPercent } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ReviewQueue } from '../components/review-queue';
import { ingestionApi } from '../services/ingestion-api';
import type { OcrPage } from '../services/ingestion-types';

function OcrPageTable({ title, hint, pages }: { title: string; hint: string; pages: OcrPage[] }) {
  return (
    <Card title={`${title} (${pages.length})`} className="mt-6">
      {pages.length === 0 ? (
        <EmptyView title="Nothing here" hint={hint} />
      ) : (
        <Table label={title}>
          <thead>
            <tr>
              <Th>Document</Th>
              <Th>Page</Th>
              <Th>Confidence</Th>
              <Th>Status</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {pages.map((page) => (
              <tr key={`${page.document_id}-${page.page_number}`}>
                <Td className="max-w-xs break-words">
                  <Link to={`/documents/${page.document_id}`} className="font-medium text-blue-700 underline">
                    {page.file_name}
                  </Link>
                </Td>
                <Td>{page.page_number}</Td>
                <Td>{formatPercent(page.ocr_confidence)}</Td>
                <Td>
                  <StatusBadge status={page.ocr_status} />
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  );
}

export function OcrQualityPage() {
  const ocr = useLiveData(ingestionApi.ocr, []);
  const { isAdmin } = useRole();

  return (
    <>
      <PageHeader title="OCR Quality & Review" subtitle="Confidence of scanned pages (85%+ accepted, 70–84% flagged, below 70% retried) and the review queue." />
      {ocr.loading && !ocr.data && <LoadingView />}
      {ocr.error && !ocr.data && <ErrorView message={ocr.error} onRetry={ocr.reload} />}
      {ocr.data && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <StatCard label="Pages OCR'd" value={formatNumber(ocr.data.pages_ocr)} />
            <StatCard label="Average confidence" value={formatPercent(ocr.data.avg_confidence)} />
            <StatCard label="Failed pages" value={formatNumber(ocr.data.failed.length)} tone={ocr.data.failed.length > 0 ? 'bad' : 'default'} />
            <StatCard label="Needs review" value={formatNumber(ocr.data.needs_review.length)} tone={ocr.data.needs_review.length > 0 ? 'warn' : 'default'} />
          </div>
          <ReviewQueue pages={ocr.data.needs_review} isAdmin={isAdmin} />
          <OcrPageTable title="Low-confidence pages" hint="No low-confidence pages." pages={ocr.data.low_confidence} />
          <OcrPageTable title="Failed OCR pages" hint="No OCR failures." pages={ocr.data.failed} />
        </>
      )}
    </>
  );
}
