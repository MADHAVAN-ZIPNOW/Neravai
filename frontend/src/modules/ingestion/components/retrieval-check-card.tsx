import { useState } from 'react';
import { useRole } from '../../../hooks/role';
import { errorMessage } from '../../../lib/api-client';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { RetrievalCheck, RetrievalScores } from '../services/ingestion-types';

const GROUP_LABELS: Record<string, string> = { text: 'Paragraph text', table: 'Table rows', english: 'English', tamil: 'Tamil' };

function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? '-' : `${Math.round(value * 100)}%`;
}

function Scores({ label, scores }: { label: string; scores: RetrievalScores }) {
  return (
    <li className="flex items-center justify-between gap-3 text-sm">
      <span className="text-slate-700">{label} <span className="text-xs text-slate-500">({scores.probes} questions)</span></span>
      <span className="font-mono text-slate-900">first {percent(scores.hit_at_1)} · top 5 {percent(scores.hit_at_5)}</span>
    </li>
  );
}

/** Builds questions from the stored text and tables and shows how often the right chunk comes back. */
export function RetrievalCheckCard() {
  const { isAdmin } = useRole();
  const [result, setResult] = useState<RetrievalCheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await ingestionApi.retrievalCheck());
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Search check" actions={isAdmin ? <Button disabled={busy} onClick={run}>{busy ? 'Checking…' : 'Run search check'}</Button> : undefined}>
      <p className="text-xs text-slate-600">
        Takes up to 60 stored chunks, writes a keyword question from each (for tables: a row's first cells and a column name), and
        checks whether that chunk comes back among the top 5. Questions are built from your own text, so real questions can do worse.
      </p>
      {!isAdmin && <p className="mt-2 text-sm text-slate-600">Running it needs the admin role.</p>}
      {busy && <LoadingView label="Loading the model and asking the questions…" />}
      {error && <ErrorView message={error} />}
      {result && result.probes === 0 && <p className="mt-2 text-sm text-slate-700">{result.note ?? 'Nothing to test yet.'}</p>}
      {result && result.probes > 0 && (
        <div className="mt-3 space-y-3">
          <p className="text-sm text-slate-800">
            <span className="text-2xl font-semibold">{percent(result.hit_at_5)}</span> found in the top {result.top_k ?? 5},{' '}
            <span className="font-semibold">{percent(result.hit_at_1)}</span> as the first result ({result.probes} questions).
          </p>
          <ul className="space-y-1">{Object.entries(result.by_group ?? {}).map(([name, scores]) => <Scores key={name} label={GROUP_LABELS[name] ?? name} scores={scores} />)}</ul>
          {(result.misses?.length ?? 0) > 0 && (
            <div>
              <p className="text-xs font-semibold text-slate-900">Questions that did not find their chunk</p>
              <ul className="mt-1 space-y-1">
                {result.misses?.map((miss) => (
                  <li key={miss.query} className="rounded border border-slate-200 px-2 py-1 text-xs text-slate-700">
                    <span className="font-medium">{miss.kind}: {miss.query}</span>
                    <span className="block truncate text-slate-500" title={miss.expected}>wanted: {miss.expected}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
