import { Card } from '../../../ui/card';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { useValidation } from '../hooks/use-validation';
import { buildValidationBlocks, type DetailRow, type Tone, type ValidationBlock } from './validation-blocks';

const BADGES: Record<Tone, { label: string; symbol: string; classes: string }> = {
  pass: { label: 'Pass', symbol: '✓', classes: 'bg-green-100 text-green-800' },
  review: { label: 'Needs review', symbol: '!', classes: 'bg-amber-100 text-amber-800' },
  fail: { label: 'Fail', symbol: '✕', classes: 'bg-red-100 text-red-800' },
  pending: { label: 'Pending', symbol: '…', classes: 'bg-slate-200 text-slate-700' },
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
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${badge.classes}`}>
      <span aria-hidden="true">{badge.symbol}</span>
      {badge.label}
    </span>
  );
}

function DetailList({ rows }: { rows: DetailRow[] }) {
  return (
    <ul className="divide-y divide-slate-100 rounded-md bg-slate-50 px-3">
      {rows.map((row, index) => (
        <li key={`${row.label}-${index}`} className="flex items-start gap-2 py-2 text-sm">
          {row.tone && <span aria-hidden="true" className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${ROW_DOTS[row.tone]}`} />}
          <span className="min-w-0 break-words text-slate-800">{row.label}</span>
          {row.value && <span className="ml-auto min-w-0 break-words pl-2 text-right text-slate-600">{row.value}</span>}
        </li>
      ))}
    </ul>
  );
}

function BlockCard({ block, position }: { block: ValidationBlock; position: number }) {
  const hasDetails = block.details !== undefined && block.details.length > 0;
  return (
    <li className="rounded-md border border-slate-200 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="font-medium text-slate-900">
          {position}. {block.title}
        </h3>
        <ToneBadge tone={block.tone} />
      </div>
      <p className="mt-1 break-words text-sm text-slate-700">{block.summary}</p>
      {hasDetails && block.details && (
        <details className="mt-1">
          <summary className="cursor-pointer py-3 text-sm font-medium text-blue-700">{block.detailsTitle ?? 'Details'}</summary>
          <DetailList rows={block.details} />
        </details>
      )}
    </li>
  );
}

interface ValidationPanelProps {
  documentId: number;
  /** The document's latest job; only its live events refresh this panel. */
  jobId: number | null;
}

export function ValidationPanel({ documentId, jobId }: ValidationPanelProps) {
  const validation = useValidation(documentId, jobId);
  const results = validation.data;

  return (
    <Card
      title="Validation results"
      className="mb-6"
      actions={
        results && (
          <span className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
            {results.job_id !== null && <span>Job #{results.job_id}</span>}
            <StatusBadge status={results.job_status} />
          </span>
        )
      }
    >
      {validation.loading && !results && <LoadingView label="Loading validation results…" />}
      {validation.error && !results && <ErrorView message={validation.error} onRetry={validation.reload} />}
      {!validation.loading && !validation.error && !results && (
        <EmptyView title="No validation results yet" hint="They appear once the pipeline has processed this document." />
      )}
      {results && (
        <ol className="grid gap-3 lg:grid-cols-2">
          {buildValidationBlocks(results).map((block, index) => (
            <BlockCard key={block.key} block={block} position={index + 1} />
          ))}
        </ol>
      )}
    </Card>
  );
}
