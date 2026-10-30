import { useRef, useState, type DragEvent } from 'react';
import { Link } from 'react-router-dom';
import { useRole } from '../../../hooks/role';
import { errorMessage } from '../../../lib/api-client';
import { formatBytes } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { PageHeader } from '../../../ui/page-header';
import { ingestionApi } from '../services/ingestion-api';

export function UploadPage() {
  const { isAdmin } = useRole();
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

  if (!isAdmin) {
    return (
      <>
        <PageHeader title="Upload" subtitle="Any document format. Uploaded files go through the same pipeline as the incoming folder." />
        <Card>
          <p role="status" className="text-sm text-slate-700">
            Uploading needs the admin role. You can still watch documents in the pipeline.
          </p>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Upload" subtitle="Any document format. Uploaded files go through the same pipeline as the incoming folder." />
      <Card>
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`rounded-lg border-2 border-dashed p-8 text-center ${dragging ? 'border-blue-600 bg-blue-50' : 'border-slate-300'}`}
        >
          <p className="font-medium text-slate-800">Drag and drop files here</p>
          <p className="mt-1 text-sm text-slate-600">or</p>
          <input ref={inputRef} type="file" multiple className="sr-only" aria-label="Choose files to upload" onChange={(event) => addFiles(event.target.files)} />
          <Button variant="secondary" className="mt-3" onClick={() => inputRef.current?.click()}>
            Choose files
          </Button>
        </div>

        {files.length > 0 && (
          <div className="mt-4">
            <ul className="divide-y divide-slate-100">
              {files.map((file, index) => (
                <li key={`${file.name}-${index}`} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span className="min-w-0 break-words">
                    {file.name} <span className="text-slate-500">({formatBytes(file.size)})</span>
                  </span>
                  <Button variant="secondary" onClick={() => setFiles((current) => current.filter((_, i) => i !== index))}>
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
            <Button className="mt-4" disabled={busy} onClick={handleUpload}>
              {busy ? 'Uploading…' : `Upload ${files.length} file${files.length === 1 ? '' : 's'}`}
            </Button>
          </div>
        )}

        {error && (
          <p role="alert" className="mt-4 break-words text-sm text-red-700">
            {error}
          </p>
        )}
        {accepted && (
          <div role="status" className="mt-4 rounded-md border border-green-200 bg-green-50 p-3 text-sm text-green-800">
            <p className="font-medium">
              {accepted.length} file{accepted.length === 1 ? '' : 's'} accepted and queued.{' '}
              <Link to="/pipeline" className="underline">
                Watch them in the pipeline
              </Link>
            </p>
            <ul className="mt-1 list-inside list-disc break-words">
              {accepted.map((name) => (
                <li key={name}>{name}</li>
              ))}
            </ul>
          </div>
        )}
      </Card>
    </>
  );
}
