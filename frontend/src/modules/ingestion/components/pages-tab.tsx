import { useLiveData } from '../../../hooks/use-live-data';
import { formatPercent } from '../../../lib/format';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { PageRow } from '../services/ingestion-types';

const COLUMNS: Column<PageRow>[] = [
  { header: 'Page', cell: (page) => page.page_number },
  {
    header: 'Method',
    cell: (page) => (page.extraction_method === 'ocr' ? `OCR${page.ocr_dpi ? ` @ ${page.ocr_dpi} dpi` : ''}` : 'Native text'),
    className: 'whitespace-nowrap',
  },
  { header: 'OCR confidence', cell: (page) => formatPercent(page.ocr_confidence) },
  { header: 'OCR status', cell: (page) => <StatusBadge status={page.ocr_status} /> },
  {
    header: 'Review',
    cell: (page) => (
      <span title={page.review_reason ?? undefined}>
        {page.table_status === 'TABLE_NEEDS_REVIEW' && <StatusBadge status={page.table_status} />}{' '}
        {page.review_reason ?? (page.table_status === 'TABLE_NEEDS_REVIEW' ? '' : '—')}
      </span>
    ),
    clamp: true,
    width: 'w-56',
  },
  { header: 'Layout', cell: (page) => page.layout_type ?? '—' },
  { header: 'Text', cell: (page) => <span title={page.text_preview}>{page.text_preview}</span>, clamp: true, width: 'w-80' },
];

export function PagesTab({ id }: { id: number }) {
  const pages = useLiveData(() => ingestionApi.documentPages(id), [id]);
  if (pages.loading && !pages.data) return <LoadingView />;
  if (pages.error && !pages.data) return <ErrorView message={pages.error} onRetry={pages.reload} />;
  return (
    <PagedTable
      label="Pages"
      columns={COLUMNS}
      rows={pages.data ?? []}
      rowKey={(page) => page.page_number}
      empty={<EmptyView title="No pages extracted yet" />}
    />
  );
}
