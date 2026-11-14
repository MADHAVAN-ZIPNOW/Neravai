import { formatDateTime, formatNumber } from '../../../lib/format';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView } from '../../../ui/view-states';
import type { DocumentVersionRow } from '../services/ingestion-types';

function ageLabel(version: DocumentVersionRow, newestNumber: number): { text: string; tone: string } {
  if (version.is_active) return { text: 'Current (searchable)', tone: 'bg-green-700 text-white' };
  if (version.version_number === newestNumber) return { text: 'New (not active yet)', tone: 'bg-blue-700 text-white' };
  return { text: 'Old version', tone: 'bg-slate-500 text-white' };
}

function buildColumns(newestNumber: number): Column<DocumentVersionRow>[] {
  return [
    { header: 'Version', cell: (v) => <span className="font-medium">v{v.version_number}</span> },
    {
      header: 'Role',
      cell: (v) => {
        const age = ageLabel(v, newestNumber);
        return <span className={`inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${age.tone}`}>{age.text}</span>;
      },
    },
    { header: 'Status', cell: (v) => <StatusBadge status={v.version_status} /> },
    { header: 'Pages', cell: (v) => formatNumber(v.page_count) },
    { header: 'Chunks', cell: (v) => formatNumber(v.chunk_count) },
    { header: 'Created', cell: (v) => formatDateTime(v.created_at), className: 'whitespace-nowrap' },
    { header: 'Indexed', cell: (v) => formatDateTime(v.indexed_at), className: 'whitespace-nowrap' },
    { header: 'Archived', cell: (v) => formatDateTime(v.archived_at), className: 'whitespace-nowrap' },
    {
      header: 'Notes',
      cell: (v) => (v.alternate_of_version_id === null ? '—' : `Same text as version id ${v.alternate_of_version_id} (alternate format)`),
      clamp: true,
      width: 'w-56',
    },
  ];
}

/** Every version, newest first, with old vs new clearly marked. */
export function VersionsTab({ versions }: { versions: DocumentVersionRow[] }) {
  const sorted = [...versions].sort((a, b) => b.version_number - a.version_number);
  const newestNumber = sorted.length > 0 ? sorted[0].version_number : 0;
  return (
    <PagedTable
      label="Document versions"
      columns={buildColumns(newestNumber)}
      rows={sorted}
      rowKey={(v) => v.id}
      empty={<EmptyView title="No versions yet" />}
    />
  );
}
