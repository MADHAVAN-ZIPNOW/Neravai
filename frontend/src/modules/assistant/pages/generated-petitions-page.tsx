import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { errorMessage } from '../../../lib/api-client';
import { formatLabel } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ChatMark, PdfMark, RefreshMark, SubtleAction, WordMark } from '../../../ui/file-actions';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { StatusBadge } from '../../../ui/status-badge';
import { ErrorView, EmptyView, LoadingView } from '../../../ui/view-states';
import { Created, Parties, PetitionRef, TemplateName } from '../components/petition-cells';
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
    { header: 'Petition', cell: (row) => <PetitionRef id={row.document_id} /> },
    { header: 'Parties', clamp: true, cell: (row) => <Parties row={row} /> },
    { header: 'Petition type', clamp: true, cell: (row) => (row.petition_type ? formatLabel(row.petition_type) : '—') },
    { header: 'Template', clamp: true, cell: (row) => <TemplateName row={row} /> },
    { header: 'Language', cell: (row) => (row.language ? formatLabel(row.language) : '—') },
    { header: 'Status', cell: (row) => <StatusBadge status={row.status} /> },
    { header: 'Created', cell: (row) => <Created iso={row.created_at} /> },
    {
      header: 'Actions',
      cell: (row) => (
        <div className="flex items-center gap-0.5">
          <SubtleAction icon={<WordMark />} label="Word" title={`Download petition #${row.document_id} as Word`}
            disabled={busyId !== null} onClick={() => void download(row.document_id, 'docx')} />
          <SubtleAction icon={<PdfMark />} label="PDF" title={`Download petition #${row.document_id} as PDF`}
            disabled={busyId !== null} onClick={() => void download(row.document_id, 'pdf')} />
          <SubtleAction icon={<ChatMark />} label="Chat" title={`Open the chat of petition #${row.document_id}`}
            disabled={row.chat_id === null} onClick={() => navigate(`/assistant?chat=${row.chat_id}`)} />
        </div>
      ),
    },
  ];

  return (
    <div className="flex h-full min-h-0 flex-col pt-3">
      <PageHeader
        title="Generated Petitions"
        subtitle="Every petition you have generated, newest first."
        actions={<Button variant="secondary" onClick={() => void load()}><RefreshMark />Refresh</Button>}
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
