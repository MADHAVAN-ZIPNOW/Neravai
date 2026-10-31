import { useState, type ReactNode } from 'react';
import { formatDateTime, formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Modal } from '../../../ui/modal';
import { TextPager } from '../../../ui/text-pager';
import type { ChunkRow } from '../services/ingestion-types';

/** Fixed card height (px): the tab computes how many fit from this. */
export const CHUNK_CARD_HEIGHT = 136;

function pagesText(chunk: ChunkRow): string {
  return chunk.end_page === chunk.start_page ? `${chunk.start_page}` : `${chunk.start_page}–${chunk.end_page}`;
}

export function ChunkCard({ chunk, onOpen }: { chunk: ChunkRow; onOpen: () => void }) {
  return (
    <article className="flex h-full flex-col overflow-hidden rounded-md border border-slate-200 bg-white p-3">
      <div className="flex shrink-0 items-start justify-between gap-2">
        <h3 className="line-clamp-2 text-sm font-semibold text-slate-900">
          #{chunk.chunk_index} · pages {chunk.start_page}
          {chunk.end_page !== chunk.start_page && `–${chunk.end_page}`} · {formatNumber(chunk.token_count)} tokens
          {chunk.section_title && ` · ${chunk.section_title}`}
        </h3>
        <Button variant="secondary" onClick={onOpen} aria-label={`Details for chunk ${chunk.chunk_index}`}>
          Details
        </Button>
      </div>
      <p className="line-clamp-3 break-words text-sm text-slate-700">{chunk.content}</p>
    </article>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      aria-label="Copy content hash"
      className="min-h-11 shrink-0 rounded-md border border-slate-300 bg-white px-3 text-xs font-medium hover:bg-slate-100"
    >
      {copied ? 'Copied' : 'Copy'}
    </button>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-600">{label}</dt>
      <dd className="mt-0.5 break-words text-sm font-medium text-slate-900">{children}</dd>
    </div>
  );
}

function vectorText(chunk: ChunkRow): string {
  if (!chunk.has_embedding) return 'No';
  return chunk.embedding_dims === null ? 'Yes' : `Yes — ${formatNumber(chunk.embedding_dims)} dimensions`;
}

/** Full text (paged) beside the complete metadata grid. */
export function ChunkModal({ chunk, onClose }: { chunk: ChunkRow; onClose: () => void }) {
  return (
    <Modal title={`Chunk #${chunk.chunk_index}`} onClose={onClose}>
      <div className="grid h-full min-h-0 gap-4 md:grid-cols-[3fr_2fr]">
        <div className="min-h-0 overflow-hidden">
          <TextPager text={chunk.content} />
        </div>
        <dl className="grid min-h-0 grid-cols-2 content-start gap-x-3 gap-y-2 overflow-hidden">
          <Field label="Chunk id">{chunk.id}</Field>
          <Field label="Document id">{chunk.document_id}</Field>
          <Field label="Version id">{chunk.document_version_id}</Field>
          <Field label="Chunk number">{chunk.chunk_index}</Field>
          <Field label="Pages">{pagesText(chunk)}</Field>
          <Field label="Tokens">{formatNumber(chunk.token_count)}</Field>
          <Field label="Section">{chunk.section_title ?? '—'}</Field>
          <Field label="Paragraph numbers">{chunk.paragraph_numbers.length > 0 ? chunk.paragraph_numbers.join(', ') : '—'}</Field>
          <Field label="Embedding model">{chunk.embedding_model}</Field>
          <Field label="Model version">{chunk.embedding_model_version}</Field>
          <Field label="Vector stored">{vectorText(chunk)}</Field>
          <Field label="Created">{formatDateTime(chunk.created_at)}</Field>
          <div className="col-span-2 min-w-0">
            <dt className="text-xs text-slate-600">Content hash</dt>
            <dd className="mt-0.5 flex items-center gap-2">
              <code className="min-w-0 break-all text-xs text-slate-900">{chunk.content_hash}</code>
              <CopyButton text={chunk.content_hash} />
            </dd>
          </div>
        </dl>
      </div>
    </Modal>
  );
}
