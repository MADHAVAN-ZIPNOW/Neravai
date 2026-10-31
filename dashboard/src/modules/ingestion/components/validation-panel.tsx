import { useState } from 'react';
import { Modal } from '../../../ui/modal';
import { PagedList } from '../../../ui/paged-list';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { useValidation } from '../hooks/use-validation';
import { buildValidationBlocks, type DetailRow, type Tone, type ValidationBlock } from './validation-blocks';

const BADGES: Record<Tone, { label: string; symbol: string; classes: string }> = {
  pass: { label: 'Pass', symbol: '✓', classes: 'bg-green-700 text-white' },
  review: { label: 'Needs review', symbol: '!', classes: 'bg-amber-600 text-white' },
  fail: { label: 'Fail', symbol: '✕', classes: 'bg-red-700 text-white' },
  pending: { label: 'Pending', symbol: '…', classes: 'bg-slate-500 text-white' },
};

const TILES: Record<Tone, string> = {
  pass: 'border-green-400 bg-green-100 text-green-950 hover:bg-green-200',
  review: 'border-amber-400 bg-amber-100 text-amber-950 hover:bg-amber-200',
  fail: 'border-red-400 bg-red-100 text-red-950 hover:bg-red-200',
  pending: 'border-slate-300 bg-slate-100 text-slate-900 hover:bg-slate-200',
};

const ROW_DOTS: Record<Tone, string> = {
  pass: 'bg-green-500',
  review: 'bg-amber-500',
  fail: 'bg-red-500',
  pending: 'bg-slate-400',
};

function ToneBadge({ tone }: { tone: Tone }) {
  const badge = BADGES[tone];
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold ${badge.classes}`}>
      <span aria-hidden="true">{badge.symbol}</span>
      {badge.label}
    </span>
  );
}

function DetailItem({ row }: { row: DetailRow }) {
  return (
    <div className="flex h-full items-center gap-2 text-sm">
      {row.tone && <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-full ${ROW_DOTS[row.tone]}`} />}
      <span className="min-w-0 flex-1 line-clamp-2 break-words text-slate-800">{row.label}</span>
      {row.value && (
        <span className="line-clamp-2 max-w-[55%] break-words text-right text-slate-600" title={row.value}>
          {row.value}
        </span>
      )}
    </div>
  );
}

/** One block's full story: summary on top, details paged below (never scrolls). */
function BlockDetails({ block }: { block: ValidationBlock }) {
  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <div className="flex shrink-0 flex-wrap items-center gap-3">
        <ToneBadge tone={block.tone} />
        <p className="min-w-0 flex-1 break-words text-base text-slate-900">{block.summary}</p>
      </div>
      <p className="shrink-0 text-sm font-medium text-slate-600">{block.detailsTitle ?? 'Details'}</p>
      <div className="min-h-0 flex-1">
        <PagedList
          items={block.details ?? []}
          itemHeight={56}
          rowKey={(row) => `${row.label}-${row.value ?? ''}`}
          empty={<EmptyView title="No further details for this check" />}
          renderItem={(row) => <DetailItem row={row} />}
        />
      </div>
    </div>
  );
}

interface ValidationPanelProps {
  documentId: number;
  /** The document's latest job; only its live events refresh this panel. */
  jobId: number | null;
}

export function ValidationPanel({ documentId, jobId }: ValidationPanelProps) {
  const validation = useValidation(documentId, jobId);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const results = validation.data;
  const blocks = results ? buildValidationBlocks(results) : [];
  const open = blocks.find((block) => block.key === openKey) ?? null;

  if (validation.loading && !results) return <LoadingView label="Loading validation results…" />;
  if (validation.error && !results) return <ErrorView message={validation.error} onRetry={validation.reload} />;
  if (!results) return <EmptyView title="No validation results yet" hint="They appear once the pipeline has processed this document." />;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <p className="flex shrink-0 flex-wrap items-center gap-2 text-sm text-slate-600">
        {results.job_id !== null && <span>Job #{results.job_id}</span>}
        <StatusBadge status={results.job_status} />
        <span>Click a tile for details.</span>
      </p>
      <ol className="grid min-h-0 flex-1 grid-cols-2 grid-rows-6 gap-3 md:grid-cols-4 md:grid-rows-3">
        {blocks.map((block, index) => (
          <li key={block.key} className="min-h-0">
            <button
              type="button"
              onClick={() => setOpenKey(block.key)}
              aria-label={`${block.title}: ${BADGES[block.tone].label}. ${block.summary}`}
              className={`flex h-full w-full flex-col items-start gap-1 overflow-hidden rounded-lg border-2 p-3 text-left transition-colors ${TILES[block.tone]}`}
            >
              <span className="flex w-full items-start justify-between gap-2">
                <span className="line-clamp-2 text-sm font-semibold">
                  {index + 1}. {block.title}
                </span>
                <ToneBadge tone={block.tone} />
              </span>
              <span className="line-clamp-3 break-words text-sm">{block.summary}</span>
            </button>
          </li>
        ))}
      </ol>
      {open && (
        <Modal title={open.title} onClose={() => setOpenKey(null)}>
          <BlockDetails block={open} />
        </Modal>
      )}
    </div>
  );
}
