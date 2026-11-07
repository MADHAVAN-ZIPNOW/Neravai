import { Link } from 'react-router-dom';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PagedTable, type Column } from '../../../ui/paged-table';
import { PageHeader } from '../../../ui/page-header';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { RetrievalCheckCard } from '../components/retrieval-check-card';
import { ingestionApi } from '../services/ingestion-api';
import type { QualityScorecard, ScoreCriterion } from '../services/ingestion-types';

type Problem = QualityScorecard['documents_with_problems'][number];

const GRADE_TONE: Record<string, string> = {
  A: 'bg-green-100 text-green-800', B: 'bg-lime-100 text-lime-800', C: 'bg-amber-100 text-amber-800',
  D: 'bg-orange-100 text-orange-800', F: 'bg-red-100 text-red-800',
};

const PROBLEM_COLUMNS: Column<Problem>[] = [
  { header: 'Document', cell: (item) => <Link to={`/documents/${item.document_id}`} className="font-medium text-blue-700 underline">{item.file_name}</Link>, clamp: true, width: 'w-80' },
  { header: 'Readable', cell: (item) => item.ok },
  { header: 'Doubtful', cell: (item) => item.suspect },
  { header: 'Unreadable', cell: (item) => item.garbled },
];

function CriterionRow({ item }: { item: ScoreCriterion }) {
  const percent = item.value === null ? null : Math.round(item.value * 100);
  const tone = percent === null ? 'bg-slate-300' : percent >= 95 ? 'bg-green-600' : percent >= 70 ? 'bg-amber-500' : 'bg-red-600';
  return (
    <li className="space-y-1">
      <p className="flex items-baseline justify-between gap-2 text-sm">
        <span className="font-medium text-slate-900">{item.label} <span className="text-xs font-normal text-slate-500">(weight {item.weight}%)</span></span>
        <span className="font-semibold text-slate-900">{percent === null ? 'nothing yet' : `${percent}%`}</span>
      </p>
      <div className="h-2 overflow-hidden rounded bg-slate-100" aria-hidden="true">
        <div className={`h-full ${tone}`} style={{ width: `${percent ?? 0}%` }} />
      </div>
      <p className="text-xs text-slate-600">{item.detail}</p>
    </li>
  );
}

/** A grade for what is stored, the numbers behind it, and an honest list of what it does not cover. */
export function QualityPage() {
  const card = useLiveData(ingestionApi.scorecard, []);
  const data = card.data;
  return (
    <div className="flex h-full min-h-[34rem] flex-col gap-3">
      <PageHeader title="Quality" subtitle="How reliable is what is stored? Unreadable text caps the grade." />
      {card.loading && !data && <LoadingView />}
      {card.error && !data && <ErrorView message={card.error} onRetry={card.reload} />}
      {data && data.score === null && <EmptyView title="Nothing is stored yet" hint="Load some files first; the rating appears once there are chunks." />}
      {data && data.score !== null && (
        <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
          <div className="flex min-h-0 flex-col gap-4">
          <Card title="Storage rating">
            <div className="flex items-center gap-4">
              <span className={`rounded-xl px-5 py-2 text-5xl font-bold ${GRADE_TONE[data.grade] ?? 'bg-slate-100 text-slate-800'}`}>{data.grade}</span>
              <p className="text-sm text-slate-700"><span className="text-2xl font-semibold text-slate-900">{data.score}</span> / 100 over {formatNumber(data.chunks)} chunks. {data.unreadable_chunks > 0 ? `${formatNumber(data.unreadable_chunks)} unreadable chunk(s) are capping this grade.` : 'No unreadable text is stored.'}</p>
            </div>
            <ul className="mt-4 space-y-3">{data.criteria.map((item) => <CriterionRow key={item.name} item={item} />)}</ul>
          </Card>
          <RetrievalCheckCard />
          </div>
          <div className="flex min-h-0 flex-col gap-4">
            <Card title="Not measured by this grade">
              <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{data.not_measured.map((line) => <li key={line}>{line}</li>)}</ul>
            </Card>
            <div className="min-h-0 flex-1">
              <Card fill title="Documents with doubtful or unreadable text">
                <PagedTable label="Documents with problems" columns={PROBLEM_COLUMNS} rows={data.documents_with_problems} rowKey={(item) => item.document_id} empty={<EmptyView title="No document has doubtful text" />} />
              </Card>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
