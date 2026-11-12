import { formatPercent } from '../../../lib/format';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { EmptyView } from '../../../ui/view-states';
import type { RemovedFact } from '../types';

const COLUMNS: Column<RemovedFact>[] = [
  { header: 'Fact type', cell: (row) => row.fact_type },
  { header: 'Variable', cell: (row) => row.variable ?? 'removed only' },
  { header: 'Page', cell: (row) => row.page ?? '—' },
  { header: 'Section', cell: (row) => row.section ?? '—', clamp: true },
  { header: 'Confidence', cell: (row) => formatPercent(row.confidence) },
  {
    header: 'Check',
    cell: (row) => (row.needs_confirmation ? <span className="font-medium text-amber-800">Please confirm</span> : 'OK'),
  },
  { header: 'Preview', cell: (row) => row.preview, clamp: true },
];

export function FactsTab({ facts }: { facts: RemovedFact[] }) {
  return (
    <PagedTable
      label="Facts removed from the template"
      columns={COLUMNS}
      rows={facts}
      rowKey={(row) => `${row.fact_type}-${row.page}-${row.preview}`}
      empty={<EmptyView title="No client facts were found" />}
    />
  );
}
