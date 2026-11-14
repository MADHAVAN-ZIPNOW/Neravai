import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorMessage } from '../../../lib/api-client';
import { formatNumber } from '../../../lib/format';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { VectorInfo } from '../services/ingestion-types';

const SHOWN_VALUES = 12;
const STRIP_HEIGHT = 56;

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 rounded bg-slate-50 px-2 py-1">
      <dt className="text-[11px] text-slate-600">{label}</dt>
      <dd className="truncate font-mono text-xs font-medium text-slate-900">{value}</dd>
    </div>
  );
}

/** All values as bars from a centre line: green above zero, red below. Same scale for every bar. */
function ValueStrip({ values }: { values: number[] }) {
  const largest = Math.max(...values.map((value) => Math.abs(value)), 1e-9);
  const middle = STRIP_HEIGHT / 2;
  return (
    <svg role="img" aria-label={`Bar chart of all ${values.length} vector values`} viewBox={`0 0 ${values.length} ${STRIP_HEIGHT}`} preserveAspectRatio="none" className="h-14 w-full rounded bg-slate-50">
      <line x1={0} x2={values.length} y1={middle} y2={middle} stroke="#cbd5e1" strokeWidth={0.5} />
      {values.map((value, index) => {
        const height = (Math.abs(value) / largest) * middle;
        return <rect key={index} x={index} width={1} y={value >= 0 ? middle - height : middle} height={height} fill={value >= 0 ? '#059669' : '#e11d48'} />;
      })}
    </svg>
  );
}

function CopyAll({ values }: { values: number[] }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(values));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }
  return (
    <button type="button" onClick={copy} className="min-h-11 rounded-md border border-slate-300 bg-white px-3 text-xs font-medium hover:bg-slate-100">
      {copied ? 'Copied' : `Copy all ${values.length} values`}
    </button>
  );
}

function Neighbours({ info }: { info: VectorInfo }) {
  return (
    <div className="min-w-0">
      <h4 className="text-xs font-semibold text-slate-900">Closest chunks by vector (cosine similarity)</h4>
      <ul className="mt-1 space-y-1">
        {info.neighbours.map((item) => (
          <li key={item.chunk_id} className="rounded border border-slate-200 px-2 py-1 text-xs">
            <p className="flex items-center justify-between gap-2">
              <Link to={`/documents/${item.document_id}`} title={item.file_name} className="min-w-0 truncate font-medium text-blue-700 underline">
                {item.file_name} #{item.chunk_index}
              </Link>
              <span className="shrink-0 font-mono font-semibold text-emerald-700">{(item.similarity * 100).toFixed(1)}%</span>
            </p>
            <p className="line-clamp-1 break-words text-slate-600">{item.preview}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The chunk's real stored embedding: what is in the vector column, its health numbers, and its nearest neighbours. */
export function VectorPanel({ documentId, chunkId }: { documentId: number; chunkId: number }) {
  const [info, setInfo] = useState<VectorInfo | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setInfo(null);
    setError(null);
    ingestionApi
      .chunkVector(documentId, chunkId)
      .then((result) => !cancelled && setInfo(result))
      .catch((caught: unknown) => !cancelled && setError(errorMessage(caught)));
    return () => {
      cancelled = true;
    };
  }, [documentId, chunkId]);

  if (error) return <ErrorView message={error} />;
  if (!info) return <LoadingView label="Loading vector…" />;
  return (
    <div className="grid h-full min-h-0 gap-3 overflow-hidden lg:grid-cols-2">
      <div className="flex min-h-0 min-w-0 flex-col gap-2">
        <dl className="grid shrink-0 grid-cols-3 gap-1">
          <Stat label="Dimensions" value={formatNumber(info.dims)} />
          <Stat label="Length (norm)" value={info.norm.toFixed(4)} />
          <Stat label="Mean" value={info.mean.toFixed(5)} />
          <Stat label="Min" value={info.min.toFixed(4)} />
          <Stat label="Max" value={info.max.toFixed(4)} />
        </dl>
        <ValueStrip values={info.values} />
        <p className="shrink-0 break-all font-mono text-[11px] leading-4 text-slate-700">
          [{info.values.slice(0, SHOWN_VALUES).join(', ')}, … {info.dims - SHOWN_VALUES} more]
        </p>
        <div className="shrink-0">
          <CopyAll values={info.values} />
        </div>
      </div>
      <Neighbours info={info} />
    </div>
  );
}
