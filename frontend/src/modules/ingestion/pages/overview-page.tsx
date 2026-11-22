import { Link } from 'react-router-dom';
import { useLiveEvents } from '../../../hooks/live-events';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber, formatTime } from '../../../lib/format';
import { Card } from '../../../ui/card';
import { PagedList } from '../../../ui/paged-list';
import { PageHeader } from '../../../ui/page-header';
import { StatCard } from '../../../ui/stat-card';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView, ErrorView, Skeleton, TileSkeletons } from '../../../ui/view-states';
import { AllDonePopup } from '../components/all-done-popup';
import { PipelineControl } from '../components/pipeline-control';
import { ingestionApi } from '../services/ingestion-api';
import type { OverviewMetrics } from '../services/ingestion-types';

type Tone = 'default' | 'good' | 'warn' | 'bad';
interface Tile {
  label: string;
  value: number;
  tone: Tone;
  hint: string;
}

/** Each received file is in exactly one of these boxes, so the five numbers add up to "Files received". */
function fileTiles(metrics: OverviewMetrics): Tile[] {
  return [
    { label: 'In vector DB', value: metrics.in_vector_db, tone: 'good', hint: 'Every page is searchable' },
    { label: 'Partly in vector DB', value: metrics.partly_in_vector_db, tone: metrics.partly_in_vector_db > 0 ? 'warn' : 'default', hint: 'Some pages are held back for review' },
    { label: 'Needs review: not in DB', value: metrics.needs_review, tone: metrics.needs_review > 0 ? 'warn' : 'default', hint: 'Nothing searchable yet. Open the file and use Pages needing review' },
    { label: 'In progress or waiting', value: metrics.in_progress, tone: 'default', hint: 'Not finished yet. See Pipeline control below' },
    { label: 'Failed or skipped', value: metrics.failed_or_skipped, tone: metrics.failed_or_skipped > 0 ? 'bad' : 'default', hint: 'Rejected files and duplicates. See Errors & Retries' },
  ];
}

function dataTiles(metrics: OverviewMetrics): Tile[] {
  return [
    { label: 'Pages read', value: metrics.pages_total, tone: 'default', hint: 'All pages of all files' },
    { label: 'Pages held for review', value: metrics.pages_held, tone: metrics.pages_held > 0 ? 'warn' : 'default', hint: 'Kept out of the vector DB' },
    { label: 'Chunks stored', value: metrics.chunks_total, tone: 'default', hint: 'Pieces of text in the database' },
    { label: 'Vectors stored', value: metrics.vectors_total, tone: 'good', hint: 'Chunks that can be searched' },
    { label: 'Chunks waiting for a vector', value: metrics.chunks_without_vector, tone: metrics.chunks_without_vector > 0 ? 'warn' : 'default', hint: 'Stored, but not searchable yet' },
    { label: 'Unreadable chunks in DB', value: metrics.unreadable_chunks, tone: metrics.unreadable_chunks > 0 ? 'bad' : 'good', hint: 'Garbled text that was stored. Should be 0' },
  ];
}

function TileRow({ tiles }: { tiles: Tile[] }) {
  return (
    <div className={`grid grid-cols-2 gap-3 ${tiles.length > 5 ? 'md:grid-cols-6' : 'md:grid-cols-5'}`}>
      {tiles.map((tile) => (
        <StatCard key={tile.label} label={tile.label} value={formatNumber(tile.value)} tone={tile.tone} hint={tile.hint} />
      ))}
    </div>
  );
}

function FilesTotal({ metrics }: { metrics: OverviewMetrics }) {
  const parts = fileTiles(metrics).map((tile) => formatNumber(tile.value));
  return (
    <p className="text-sm text-slate-700">
      <span className="text-lg font-semibold text-slate-900">{formatNumber(metrics.files_received)} files received</span>
      {' = '}
      {parts.join(' + ')}
    </p>
  );
}

export function OverviewPage() {
  const metrics = useLiveData(ingestionApi.overview, []);
  const { recentEvents } = useLiveEvents();

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Overview" subtitle="Live health of the ingestion pipeline." />
      <AllDonePopup metrics={metrics.data} />

      <div className="shrink-0 space-y-3">
        {metrics.loading && !metrics.data && (
          <>
            <Skeleton className="h-6 w-80" />
            <TileSkeletons count={5} />
            <TileSkeletons count={6} />
          </>
        )}
        {metrics.error && !metrics.data && <ErrorView message={metrics.error} onRetry={metrics.reload} />}
        {metrics.data && (
          <>
            <FilesTotal metrics={metrics.data} />
            <TileRow tiles={fileTiles(metrics.data)} />
            <TileRow tiles={dataTiles(metrics.data)} />
          </>
        )}
      </div>

      <div className="mt-4 grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
        <Card fill title="Pipeline control" actions={<Link to="/pipeline" className="text-sm font-semibold text-[#0f6cbd] hover:underline">Pipeline view</Link>}>
          <PipelineControl />
        </Card>

        <Card fill title="Live activity">
          <PagedList
            items={recentEvents}
            itemHeight={56}
            rowKey={(event) => `${event.job_id}-${event.created_at}-${event.stage}`}
            empty={<EmptyView title="Waiting for activity" hint="Pipeline events appear here as they happen." />}
            renderItem={(event) => (
              <div className="flex h-full flex-col justify-center text-sm">
                <p className="flex items-center gap-2">
                  <span className="shrink-0 text-slate-500">{formatTime(event.created_at)}</span>
                  <span className="min-w-0 truncate font-medium" title={event.file_name}>{event.file_name}</span>
                  <StatusBadge status={event.stage} />
                </p>
                {event.message && <p className="truncate text-slate-600" title={event.message}>{event.message}</p>}
              </div>
            )}
          />
        </Card>
      </div>
    </div>
  );
}
