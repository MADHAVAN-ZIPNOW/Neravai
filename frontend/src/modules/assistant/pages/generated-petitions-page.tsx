import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { errorMessage } from '../../../lib/api-client';
import { formatDateTime, formatLabel } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { StatusBadge } from '../../../ui/status-badge';
import { ErrorView, EmptyView, LoadingView } from '../../../ui/view-states';
import { assistantApi } from '../services/assistant-api';
import type { GeneratedPetition } from '../types';

type Format = 'docx' | 'pdf';

export function GeneratedPetitionsPage() {
  const navigate = useNavigate();
  const [rows, setRows] = useState<GeneratedPetition[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const result = await assistantApi.generatedPetitions();
      setRows(result.items);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function download(id: number, format: Format) {
    setBusyId(`${id}-${format}`);
    setDownloadError(null);
    try {
      await assistantApi.downloadDocument(id, format);
    } catch (caught) {
      setDownloadError(errorMessage(caught));
    } finally {
      setBusyId(null);
    }
  }

  const columns: Column<GeneratedPetition>[] = [
    { header: 'No.', cell: (row) => `#${row.document_id}` },
    { header: 'Petitioner vs Respondent', clamp: true, cell: (row) => `${row.petitioner_name ?? '—'} vs ${row.respondent_name ?? '—'}` },
    { header: 'Petition type', clamp: true, cell: (row) => (row.petition_type ? formatLabel(row.petition_type) : '—') },
    { header: 'Template', clamp: true, cell: (row) => `${row.variant_label || row.template_name} v${row.template_version}` },
    { header: 'Language', cell: (row) => row.language ?? '—' },
    { header: 'Status', cell: (row) => <StatusBadge status={row.status} /> },
    { header: 'Created', cell: (row) => formatDateTime(row.created_at) },
    {
      header: 'Actions',
      cell: (row) => (
        <div className="flex gap-1">
          <Button className="bg-blue-700 text-white hover:bg-blue-800" disabled={busyId !== null} onClick={() => void download(row.document_id, 'docx')}>
            DOCX
          </Button>
          <Button className="bg-rose-700 text-white hover:bg-rose-800" disabled={busyId !== null} onClick={() => void download(row.document_id, 'pdf')}>
            PDF
          </Button>
          <Button
            className="bg-violet-700 text-white hover:bg-violet-800"
            disabled={row.chat_id === null}
            onClick={() => navigate(`/assistant?chat=${row.chat_id}`)}
          >
            Open chat
          </Button>
        </div>
      ),
    },
  ];

  return (
    <div className="flex h-full min-h-0 flex-col pt-3">
      <PageHeader
        title="Generated Petitions"
        subtitle="Every petition you have generated, newest first."
        actions={<Button className="bg-emerald-700 text-white hover:bg-emerald-800" onClick={() => void load()}>Refresh</Button>}
      />
      {downloadError && <p role="alert" className="mb-2 line-clamp-2 text-sm text-red-700">{downloadError}</p>}
      <div className="min-h-0 flex-1">
        <Card fill>
          {error && !rows ? (
            <ErrorView message={error} onRetry={() => void load()} />
          ) : rows === null ? (
            <LoadingView />
          ) : (
            <PagedTable
              label="Generated petitions"
              columns={columns}
              rows={rows}
              rowKey={(row) => row.document_id}
              empty={<EmptyView title="No petitions generated yet" />}
            />
          )}
        </Card>
      </div>
    </div>
  );
}
