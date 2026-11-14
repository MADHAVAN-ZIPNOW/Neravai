import { useRef, useState, type DragEvent } from 'react';
import { Link } from 'react-router-dom';
import { useRole } from '../../../hooks/role';
import { errorMessage } from '../../../lib/api-client';
import { formatBytes } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { PagedList } from '../../../ui/paged-list';
import { PageHeader } from '../../../ui/page-header';
import { EmptyView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';

const SUBTITLE = 'Any document format. Uploaded files go through the same pipeline as the incoming folder.';

export function UploadPage() {
  const { canUpload, role } = useRole();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [accepted, setAccepted] = useState<string[] | null>(null);

  function addFiles(list: FileList | null) {
    if (!list) return;
    setAccepted(null);
    setFiles((current) => [...current, ...Array.from(list)]);
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    addFiles(event.dataTransfer.files);
  }

  async function handleUpload() {
    setBusy(true);
    setError(null);
    try {
      const result = await ingestionApi.upload(files);
      setAccepted(result.accepted);
      setFiles([]);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (!canUpload) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <PageHeader title="Upload" subtitle={SUBTITLE} />
        <Card>
          <p role="status" className="text-sm text-slate-700">
            {role === 'viewer'
              ? 'Your account is read-only (viewer), so uploading is not available. Ask an admin for the uploader role. You can still watch documents in the pipeline.'
              : 'Uploading needs the uploader or admin role. You can still watch documents in the pipeline.'}
          </p>
        </Card>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Upload" subtitle={SUBTITLE} />
      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
        <Card fill title="Add files">
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            className={`flex h-full flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center ${dragging ? 'border-fuchsia-600 bg-fuchsia-50' : 'border-slate-300'}`}
          >
            <p className="font-medium text-slate-800">Drag and drop files here</p>
            <p className="mt-1 text-sm text-slate-600">or</p>
            <input ref={inputRef} type="file" multiple className="sr-only" aria-label="Choose files to upload" onChange={(event) => addFiles(event.target.files)} />
            <Button variant="secondary" className="mt-3" onClick={() => inputRef.current?.click()}>
              Choose files
            </Button>
          </div>
        </Card>

        <Card
          fill
          title={accepted ? `Accepted (${accepted.length})` : `Selected files (${files.length})`}
          actions={
            accepted ? (
              <Link to="/pipeline" className="text-sm font-medium text-blue-700 underline">
                Watch them in the pipeline
              </Link>
            ) : (
              <Button disabled={busy || files.length === 0} onClick={handleUpload}>
                {busy ? 'Uploading…' : `Upload ${files.length} file${files.length === 1 ? '' : 's'}`}
              </Button>
            )
          }
        >
          <div className="flex h-full min-h-0 flex-col">
            {error && (
              <p role="alert" className="mb-2 line-clamp-2 shrink-0 break-words text-sm text-red-700" title={error}>
                {error}
              </p>
            )}
            <div className="min-h-0 flex-1">
              {accepted ? (
                <PagedList
                  items={accepted}
                  itemHeight={44}
                  rowKey={(name) => name}
                  empty={<EmptyView title="Nothing accepted" />}
                  renderItem={(name) => (
                    <p className="flex h-full items-center truncate text-sm text-green-800" title={name}>
                      {name}
                    </p>
                  )}
                />
              ) : (
                <PagedList
                  items={files}
                  itemHeight={52}
                  rowKey={(file) => `${file.name}-${file.size}-${file.lastModified}`}
                  empty={<EmptyView title="No files selected" hint="Choose or drop files on the left." />}
                  renderItem={(file) => (
                    <div className="flex h-full items-center justify-between gap-3 text-sm">
                      <span className="min-w-0 truncate" title={file.name}>
                        {file.name} <span className="text-slate-500">({formatBytes(file.size)})</span>
                      </span>
                      <Button variant="secondary" onClick={() => setFiles((current) => current.filter((item) => item !== file))}>
                        Remove
                      </Button>
                    </div>
                  )}
                />
              )}
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
