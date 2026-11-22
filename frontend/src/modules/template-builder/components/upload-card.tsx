import { useRef, useState, type DragEvent } from 'react';
import { Button } from '../../../ui/button';
import { ErrorView, LoadingView, ProgressBar } from '../../../ui/view-states';
import type { BatchUpload } from '../hooks/use-batch-upload';
import { formatList } from '../lib/check-files';
import type { BatchLimits } from '../types';

interface UploadCardProps {
  canUpload: boolean;
  limits: BatchLimits | null;
  limitsError: string | null;
  onRetryLimits: () => void;
  upload: BatchUpload;
}

const pluralFiles = (count: number): string => `${count} file${count === 1 ? '' : 's'}`;

function progressText(upload: BatchUpload): string {
  const notAdded = upload.issues.length > 0 ? ` · ${upload.issues.length} not added` : '';
  if (upload.kind === 'zip') {
    if (upload.total === 0) return 'The ZIP was not sent.' + notAdded;
    return (upload.phase === 'sending' ? 'Uploading the ZIP…' : upload.error ? 'The ZIP was not accepted.' : 'ZIP sent. The server is unpacking it; follow it in the batch summary.') + notAdded;
  }
  if (upload.total === 0) return 'No file could be sent.' + notAdded;
  const building = upload.phase === 'done' && upload.accepted.length > 0 ? ` · ${upload.accepted.length} building` : '';
  return `${upload.sent} of ${pluralFiles(upload.total)} sent${building}${notAdded}`;
}

/** Choose or drop many petitions (PDF, Word, ...) or one ZIP of them; they build one after the other. */
export function UploadCard({ canUpload, limits, limitsError, onRetryLimits, upload }: UploadCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const sending = upload.phase === 'sending';
  const disabled = !canUpload || !limits || sending;
  const accept = limits ? [...limits.formats.flatMap((format) => format.extensions), '.zip'].join(',') : undefined;

  function handleFiles(list: FileList | null) {
    if (list && list.length > 0) upload.start(Array.from(list));
    if (inputRef.current) inputRef.current.value = '';
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!disabled) handleFiles(event.dataTransfer.files);
  }

  if (limitsError && !limits) return <ErrorView message={limitsError} onRetry={onRetryLimits} />;
  if (!limits) return <LoadingView label="Loading upload limits…" />;

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={`flex flex-col gap-3 rounded-lg border border-dashed px-4 py-4 transition-colors ${
        dragging ? 'border-[#0f6cbd] bg-[#ebf3fc]' : 'border-[#c8c6c4] bg-[#faf9f8]'}`}
    >
      <div className="flex items-center gap-3">
        <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[#ebf3fc] text-[#0f6cbd]">
          <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M6 14H5a3.5 3.5 0 0 1-.4-7A5 5 0 0 1 14.3 6 3.5 3.5 0 0 1 15 13h-1M10 9v8M7.5 11.5 10 9l2.5 2.5" />
          </svg>
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-[#242424]">{sending ? 'Uploading…' : 'Drag petitions or a ZIP here'}</p>
          <p className="text-xs text-[#616161]">PDF, Word, scans or photos, or one ZIP of many</p>
        </div>
      </div>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={accept}
        className="sr-only"
        aria-label="Choose petition files"
        onChange={(event) => handleFiles(event.target.files)}
      />
      <Button disabled={disabled} onClick={() => inputRef.current?.click()} className="self-start">
        Browse files
      </Button>
      <p className="text-xs text-slate-600">
        {canUpload
          ? `Up to ${limits.max_files_per_batch} files at once, ${limits.max_file_mb} MB each, or one ZIP of up to ${limits.max_zip_mb} MB ` +
            `(${limits.max_zip_members} files inside). Accepted: ${formatList(limits)}.`
          : 'Your account cannot upload. Ask an admin for the uploader role.'}
      </p>
      {upload.phase !== 'idle' && (
        <div className="flex flex-col gap-1" aria-live="polite">
          {upload.kind === 'files' && upload.total > 0 && (
            <div
              role="progressbar"
              aria-label="Upload progress"
              aria-valuemin={0}
              aria-valuemax={upload.total}
              aria-valuenow={upload.sent}
              className="h-1 overflow-hidden rounded-full bg-[#e0e0e0]"
            >
              <div className="h-full rounded-full bg-[#0f6cbd] transition-all" style={{ width: `${(100 * upload.sent) / upload.total}%` }} />
            </div>
          )}
          {upload.kind === 'zip' && sending && (
            <ProgressBar label="Uploading the ZIP" />
          )}
          <p className="text-sm text-slate-800">{progressText(upload)}</p>
          {upload.error && (
            <p role="alert" className="break-words text-sm text-red-700">
              {upload.error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
