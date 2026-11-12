import { useRef, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { formatBytes } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { templateBuilderApi } from '../services/template-builder-api';
import type { BuildSummary } from '../types';

const MAX_BYTES = 25 * 1024 * 1024;
const ALLOWED = /\.(pdf|docx)$/i;

interface UploadCardProps {
  canUpload: boolean;
  onUploaded: (build: BuildSummary) => void;
}

/** Choose one PDF or Word file (max 25 MB) and start a build. */
export function UploadCard({ canUpload, onUploaded }: UploadCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  async function handleFile(file: File | undefined) {
    if (!file) return;
    setNote(null);
    if (!ALLOWED.test(file.name)) return setError('Please choose a PDF or Word (.docx) file.');
    if (file.size > MAX_BYTES) return setError(`This file is ${formatBytes(file.size)}. The limit is 25 MB.`);
    setBusy(true);
    setError(null);
    try {
      const build = await templateBuilderApi.upload(file);
      setNote(`${file.name} was uploaded and is being analysed.`);
      onUploaded(build);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.docx"
        className="sr-only"
        aria-label="Choose a petition file"
        onChange={(event) => void handleFile(event.target.files?.[0])}
      />
      <Button disabled={!canUpload || busy} onClick={() => inputRef.current?.click()} className="bg-fuchsia-700 hover:bg-fuchsia-800">
        {busy ? 'Uploading and starting…' : 'Choose PDF or DOCX'}
      </Button>
      <p className="text-xs text-slate-600">
        {canUpload ? 'One file at a time, up to 25 MB.' : 'Your account cannot upload. Ask an admin for the uploader role.'}
      </p>
      {busy && (
        <div role="progressbar" aria-label="Uploading" className="h-2 overflow-hidden rounded-full bg-slate-200">
          <div className="h-full w-1/2 animate-pulse rounded-full bg-fuchsia-600" />
        </div>
      )}
      {error && (
        <p role="alert" className="line-clamp-3 break-words text-sm text-red-700" title={error}>
          {error}
        </p>
      )}
      {note && <p role="status" className="line-clamp-2 break-words text-sm text-green-800">{note}</p>}
    </div>
  );
}
