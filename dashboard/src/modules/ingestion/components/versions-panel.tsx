import { formatDateTime, formatNumber } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { StatusBadge } from '../../../ui/status-badge';
import { Table, Td, Th } from '../../../ui/table';
import { EmptyView } from '../../../ui/view-states';
import type { DocumentVersionRow } from '../services/ingestion-types';

function ageLabel(version: DocumentVersionRow, newestNumber: number): { text: string; tone: string } {
  if (version.is_active) return { text: 'Current (searchable)', tone: 'bg-green-600 text-white' };
  if (version.version_number === newestNumber) return { text: 'New (not active yet)', tone: 'bg-blue-600 text-white' };
  return { text: 'Old version', tone: 'bg-slate-500 text-white' };
}

export function VersionsPanel({ versions }: { versions: DocumentVersionRow[] }) {
  const sorted = [...versions].sort((a, b) => b.version_number - a.version_number);
  const newestNumber = sorted.length > 0 ? sorted[0].version_number : 0;

  return (
    <Card title={`Versions (${versions.length})`} className="mb-6">
      {sorted.length === 0 ? (
        <EmptyView title="No versions yet" />
      ) : (
        <Table label="Document versions">
          <thead>
            <tr>
              <Th>Version</Th>
              <Th>Role</Th>
              <Th>Status</Th>
              <Th>Pages</Th>
              <Th>Chunks</Th>
              <Th>Created</Th>
              <Th>Indexed</Th>
              <Th>Archived</Th>
              <Th>Notes</Th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {sorted.map((version) => {
              const age = ageLabel(version, newestNumber);
              return (
                <tr key={version.id} className={version.is_active ? 'bg-green-50' : undefined}>
                  <Td className="whitespace-nowrap font-medium">v{version.version_number}</Td>
                  <Td>
                    <span className={`inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${age.tone}`}>{age.text}</span>
                  </Td>
                  <Td>
                    <StatusBadge status={version.version_status} />
                  </Td>
                  <Td>{formatNumber(version.page_count)}</Td>
                  <Td>{formatNumber(version.chunk_count)}</Td>
                  <Td className="whitespace-nowrap">{formatDateTime(version.created_at)}</Td>
                  <Td className="whitespace-nowrap">{formatDateTime(version.indexed_at)}</Td>
                  <Td className="whitespace-nowrap">{formatDateTime(version.archived_at)}</Td>
                  <Td className="max-w-xs break-words text-slate-600">
                    {version.alternate_of_version_id === null
                      ? '—'
                      : `Same text as version id ${version.alternate_of_version_id} (alternate format)`}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      )}
    </Card>
  );
}
