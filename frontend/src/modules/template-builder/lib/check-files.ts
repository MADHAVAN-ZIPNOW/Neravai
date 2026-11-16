import { formatBytes } from '../../../lib/format';
import type { BatchLimits } from '../types';

const BYTES_PER_MB = 1024 * 1024;

/** One file that was not sent, or that the server refused or already had. */
export interface FileIssue {
  fileName: string;
  reason: string;
  kind: 'skipped' | 'rejected' | 'duplicate';
}

export interface CheckedFiles {
  ok: File[];
  skipped: FileIssue[];
}

const skip = (file: File, reason: string): FileIssue => ({ fileName: file.name, reason, kind: 'skipped' });

function allowedExtensions(limits: BatchLimits): string[] {
  return limits.formats.flatMap((format) => format.extensions.map((extension) => extension.toLowerCase()));
}

/** The labels of the accepted formats for a sentence, e.g. "PDF, Word (.docx)". */
export function formatList(limits: BatchLimits): string {
  return limits.formats.map((format) => format.label).join(', ');
}

/** Checks the chosen files against the server's limits. Bad files are skipped with a reason; the rest can be sent. */
export function checkFiles(files: File[], limits: BatchLimits): CheckedFiles {
  const extensions = allowedExtensions(limits);
  const maxBytes = limits.max_file_mb * BYTES_PER_MB;
  const seen = new Set<string>();
  const ok: File[] = [];
  const skipped: FileIssue[] = [];

  for (const file of files) {
    const name = file.name.toLowerCase();
    const signature = `${name}|${file.size}`;
    if (file.size === 0) skipped.push(skip(file, 'The file is empty.'));
    else if (!extensions.some((extension) => name.endsWith(extension))) {
      skipped.push(skip(file, `Only ${formatList(limits)} files are accepted.`));
    } else if (file.size > maxBytes) {
      skipped.push(skip(file, `This file is ${formatBytes(file.size)}. The limit is ${limits.max_file_mb} MB.`));
    } else if (seen.has(signature)) skipped.push(skip(file, 'Chosen twice; only one copy is sent.'));
    else if (ok.length >= limits.max_files_per_batch) {
      skipped.push(skip(file, `A batch holds at most ${limits.max_files_per_batch} files; this one was left out.`));
    } else {
      seen.add(signature);
      ok.push(file);
    }
  }
  return { ok, skipped };
}

export const isZip = (file: File): boolean => file.name.toLowerCase().endsWith('.zip');

/** What to send: one ZIP, or a list of files, plus the files that were left out (with a reason each). */
export interface UploadPlan {
  zip: File | null;
  ok: File[];
  skipped: FileIssue[];
}

/**
 * Chooses between "one ZIP" and "several files". A ZIP and single files are not mixed (that would make two batches);
 * the user is told to send them one after the other. Only one ZIP is sent at a time.
 */
export function planUpload(files: File[], limits: BatchLimits): UploadPlan {
  const zips = files.filter(isZip);
  const others = files.filter((file) => !isZip(file));
  if (zips.length > 0 && others.length > 0) {
    const reason = 'Choose either one ZIP or several files, not both. Send them one after the other.';
    return { zip: null, ok: [], skipped: files.map((file) => skip(file, reason)) };
  }
  if (zips.length === 0) return { zip: null, ...checkFiles(others, limits) };

  const [first, ...rest] = zips;
  const skipped = rest.map((file) => skip(file, 'Only one ZIP at a time. Send this one after the first has finished.'));
  if (first.size === 0) return { zip: null, ok: [], skipped: [skip(first, 'The file is empty.'), ...skipped] };
  if (first.size > limits.max_zip_mb * BYTES_PER_MB) {
    const reason = `This ZIP is ${formatBytes(first.size)}. The limit is ${limits.max_zip_mb} MB.`;
    return { zip: null, ok: [], skipped: [skip(first, reason), ...skipped] };
  }
  return { zip: first, ok: [], skipped };
}

/** The files in groups of `size`, in order. */
export function chunk<T>(items: T[], size: number): T[][] {
  const groups: T[][] = [];
  for (let start = 0; start < items.length; start += Math.max(1, size)) groups.push(items.slice(start, start + size));
  return groups;
}
