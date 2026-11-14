import { useEffect, useState } from 'react';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { errorMessage } from '../../../lib/api-client';
import { formatBytes, formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { ingestionApi } from '../services/ingestion-api';
import type { ArchiveFile, ArchiveFilter } from '../services/ingestion-types';

type Notice = { tone: 'good' | 'bad'; text: string } | null;

function buildColumns(selected: Set<string>, canAdd: boolean, onToggle: (path: string) => void): Column<ArchiveFile>[] {
  const columns: Column<ArchiveFile>[] = [];
  if (canAdd) {
    columns.push({
      header: 'Add',
      cell: (file) => (
        <input type="checkbox" aria-label={`Select ${file.name}`} checked={selected.has(file.path)} onChange={() => onToggle(file.path)} className="h-5 w-5" />
      ),
    });
  }
  columns.push(
    { header: 'File', cell: (file) => <span title={file.path} className="font-medium">{file.path.split('/').slice(1).join('/')}</span>, clamp: true, width: 'w-96' },
    { header: 'Was in', cell: (file) => file.folder },
    { header: 'Size', cell: (file) => formatBytes(file.size_bytes), className: 'whitespace-nowrap' },
    { header: 'Comes back by itself?', cell: (file) => (file.in_source ? 'Yes, a Run loads it from the source' : 'No: add it here') },
  );
  return columns;
}

/** Files that Start fresh set aside. An admin picks some (or all) and adds them back into the pipeline. */
export function ArchivePage() {
  const { isAdmin } = useRole();
  const batches = useLiveData(ingestionApi.archiveBatches, []);
  const [batch, setBatch] = useState('');
  const [folder, setFolder] = useState('');
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirmAll, setConfirmAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const batchList = batches.data?.batches ?? [];
  const current = batchList.find((item) => item.name === batch) ?? batchList[0];
  const filter: ArchiveFilter = { batch: current?.name ?? '', folder, only_missing: onlyMissing };
  const files = useLiveData(() => (filter.batch ? ingestionApi.archiveFiles(filter) : Promise.resolve(null)), [filter.batch, folder, onlyMissing]);
  const items = files.data?.items ?? [];

  useEffect(() => setSelected(new Set()), [filter.batch, folder, onlyMissing]);

  function toggle(path: string) {
    const next = new Set(selected);
    if (next.has(path)) next.delete(path);
    else next.add(path);
    setSelected(next);
  }

  async function add(paths: string[], all: boolean) {
    setBusy(true);
    try {
      const result = await ingestionApi.archiveRestore(filter, paths, all);
      const missing = result.missing ? `, ${result.missing} no longer there` : '';
      setNotice({ tone: 'good', text: `${result.restored} file(s) added to the pipeline${missing}. They start processing shortly.` });
      setSelected(new Set());
      files.reload();
      batches.reload();
    } catch (caught) {
      setNotice({ tone: 'bad', text: errorMessage(caught) });
    } finally {
      setBusy(false);
      setConfirmAll(false);
    }
  }

  return (
    <div className="flex h-full min-h-[34rem] flex-col gap-2">
      <PageHeader title="Archive" subtitle="Files set aside by Start fresh. Add the ones you want back into the pipeline." />
      <ActionNotice notice={notice} onDismiss={() => setNotice(null)} />
      {batches.loading && !batches.data && <LoadingView />}
      {batches.error && !batches.data && <ErrorView message={batches.error} onRetry={batches.reload} />}
      {batches.data && batchList.length === 0 && <EmptyView title="The archive is empty" hint="Files appear here after Start fresh moves the pipeline's copies aside." />}
      {current && (
        <>
          <div className="flex shrink-0 flex-wrap items-center gap-3 text-sm text-slate-700">
            <label className="flex items-center gap-2" htmlFor="archive-batch">
              Archived on
              <select id="archive-batch" value={current.name} onChange={(event) => { setBatch(event.target.value); setFolder(''); }} className="min-h-11 rounded-md border border-slate-300 bg-white px-2">
                {batchList.map((item) => <option key={item.name} value={item.name}>{item.name} ({formatNumber(item.files)} files)</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2" htmlFor="archive-folder">
              From folder
              <select id="archive-folder" value={folder} onChange={(event) => setFolder(event.target.value)} className="min-h-11 rounded-md border border-slate-300 bg-white px-2">
                <option value="">All</option>
                {Object.entries(current.by_folder).map(([name, count]) => <option key={name} value={name}>{name} ({formatNumber(count)})</option>)}
              </select>
            </label>
            <label className="flex min-h-11 items-center gap-2">
              <input type="checkbox" checked={onlyMissing} onChange={(event) => setOnlyMissing(event.target.checked)} className="h-5 w-5" />
              Only files that will not come back by themselves
            </label>
          </div>
          {isAdmin && (
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button disabled={selected.size === 0 || busy} onClick={() => add([...selected], false)}>Add selected ({selected.size}) to pipeline</Button>
              <Button variant="secondary" disabled={items.length === 0 || busy} onClick={() => setConfirmAll(true)}>Add all {formatNumber(files.data?.total ?? 0)} shown</Button>
              <Button variant="secondary" disabled={items.length === 0} onClick={() => setSelected(new Set(items.map((file) => file.path)))}>Select all on list</Button>
            </div>
          )}
          {!isAdmin && <p className="shrink-0 text-sm text-slate-600">Adding files back needs the admin role.</p>}
          {files.data && files.data.total > items.length && <p className="shrink-0 text-xs text-slate-600">Showing the first {formatNumber(items.length)} of {formatNumber(files.data.total)}. Use the filters to narrow the list.</p>}
          <div className="min-h-0 flex-1">
            <Card fill>
              {files.loading && !files.data && <LoadingView />}
              {files.error && !files.data && <ErrorView message={files.error} onRetry={files.reload} />}
              {files.data && (
                <PagedTable label="Archived files" columns={buildColumns(selected, isAdmin, toggle)} rows={items} rowKey={(file) => file.path} empty={<EmptyView title="No files match" />} />
              )}
            </Card>
          </div>
        </>
      )}
      {confirmAll && (
        <ConfirmDialog
          title="Add all of these files to the pipeline?"
          message={`${formatNumber(files.data?.total ?? 0)} file(s) are moved out of the archive and processed again. Photos and ID cards still wait in the Images tab.`}
          confirmLabel="Add all"
          confirmVariant="primary"
          busy={busy}
          onConfirm={() => add([], true)}
          onCancel={() => setConfirmAll(false)}
        />
      )}
    </div>
  );
}
