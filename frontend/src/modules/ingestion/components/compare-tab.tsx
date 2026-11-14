import { useState } from 'react';
import { useLiveData } from '../../../hooks/use-live-data';
import { Button } from '../../../ui/button';
import { PagerBar } from '../../../ui/pager';
import { SubTabs } from '../../../ui/sub-tabs';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { ChunkRow, DocumentDetail } from '../services/ingestion-types';
import { ChunkComparePane, pageMatchRatio } from './chunk-compare-pane';
import { ChunkModal } from './chunk-details-modal';
import { FitText } from './fit-text';
import { OriginalViewer, hasPdfView } from './original-viewer';
import { PageReviewCompare, needsReview } from './page-review-compare';

type LeftView = 'original' | 'text';

function PageTextPane({ id, page }: { id: number; page: number }) {
  const text = useLiveData(() => ingestionApi.documentPageText(id, page), [id, page]);
  if (text.loading && !text.data) return <LoadingView />;
  if (text.error && !text.data) return <ErrorView message={text.error} onRetry={text.reload} />;
  return <FitText text={text.data?.text || '(no text on this page)'} />;
}

interface ChunkNavProps {
  chunk: ChunkRow;
  position: number;
  total: number;
  onChange: (position: number) => void;
  onDetails: () => void;
}

/** Steps through the chunks in order (#0, #1, #2 ...). Separate from the document-page pager on the left. */
function ChunkNav({ chunk, position, total, onChange, onDetails }: ChunkNavProps) {
  return (
    <div className="flex h-12 shrink-0 items-center justify-end gap-3 text-sm text-slate-600">
      <span aria-live="polite" className="font-medium text-slate-800">
        Chunk #{chunk.chunk_index} · {position} of {total}
      </span>
      <Button variant="secondary" onClick={onDetails} aria-label="Chunk details and metadata">
        Details
      </Button>
      <Button variant="secondary" disabled={position <= 1} onClick={() => onChange(position - 1)} aria-label="Previous chunk">
        Prev chunk
      </Button>
      <Button disabled={position >= total} onClick={() => onChange(position + 1)} aria-label="Next chunk">
        Next chunk
      </Button>
    </div>
  );
}

/** Original document on the left, one stored chunk on the right; Next chunk walks them in order. */
function ChunksCompare({ doc }: { doc: DocumentDetail }) {
  const canShowOriginal = hasPdfView(doc.file_type);
  const [position, setPosition] = useState(1);
  const [view, setView] = useState<LeftView>(canShowOriginal ? 'original' : 'text');
  const [textPage, setTextPage] = useState<number | null>(null);
  const [showDetails, setShowDetails] = useState(false);
  // Also load the chunk before this one, so the overlap with it can be highlighted.
  const offset = Math.max(position - 2, 0);
  const limit = position > 1 ? 2 : 1;
  const chunks = useLiveData(() => ingestionApi.documentChunks(doc.id, { limit, offset }), [doc.id, position]);
  const items = chunks.data?.items ?? [];
  const chunk = items[position > 1 ? 1 : 0] ?? null;
  const previous = position > 1 ? items[0] ?? null : null;
  const total = chunks.data?.total ?? 0;
  const page = textPage ?? chunk?.start_page ?? 1;
  const startText = useLiveData(
    () => (chunk ? ingestionApi.documentPageText(doc.id, chunk.start_page) : Promise.resolve(null)),
    [doc.id, chunk?.id],
  );
  const ratio = chunk && startText.data ? pageMatchRatio(chunk, startText.data.text) : null;

  function goToChunk(next: number) {
    setTextPage(null);
    setPosition(next);
  }

  if (chunks.loading && !chunks.data) return <LoadingView />;
  if (chunks.error && !chunks.data) return <ErrorView message={chunks.error} onRetry={chunks.reload} />;
  if (!chunk) return <EmptyView title="No chunks to compare yet" />;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="grid min-h-0 flex-1 gap-4 md:grid-cols-2">
        <div className="flex min-h-0 flex-col gap-2">
          {canShowOriginal && (
            <SubTabs
              label="Left view"
              value={view}
              onChange={setView}
              tabs={[
                { id: 'original', label: 'Original file', color: 'blue' },
                { id: 'text', label: 'Extracted text', color: 'orange' },
              ]}
            />
          )}
          <div className="min-h-0 flex-1 overflow-hidden">
            {view === 'original' && canShowOriginal ? <OriginalViewer id={doc.id} page={page} /> : <PageTextPane id={doc.id} page={page} />}
          </div>
          {view === 'text' && doc.page_count ? (
            <PagerBar label="Document page" page={page} pageCount={doc.page_count} onChange={setTextPage} />
          ) : null}
        </div>
        <ChunkComparePane chunk={chunk} previous={previous} ratio={ratio} />
      </div>
      <ChunkNav chunk={chunk} position={position} total={Math.max(total, 1)} onChange={goToChunk} onDetails={() => setShowDetails(true)} />
      {showDetails && <ChunkModal chunk={chunk} onClose={() => setShowDetails(false)} />}
    </div>
  );
}

type CompareMode = 'chunks' | 'review';

/** What is searchable (chunks, checked against the original) and what is held back (pages awaiting a decision). */
export function CompareTab({ doc }: { doc: DocumentDetail }) {
  const pages = useLiveData(() => ingestionApi.documentPages(doc.id), [doc.id]);
  const [chosen, setChosen] = useState<CompareMode | null>(null);
  const reviewPages = (pages.data ?? []).filter(needsReview);
  // A document with nothing searchable opens straight on the pages that need a decision.
  const mode = chosen ?? (doc.chunk_count === 0 && reviewPages.length > 0 ? 'review' : 'chunks');

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      {reviewPages.length > 0 && (
        <SubTabs
          label="Compare mode"
          value={mode}
          onChange={setChosen}
          tabs={[
            { id: 'chunks', label: 'Stored chunks', color: 'cyan', count: doc.chunk_count },
            { id: 'review', label: 'Pages needing review', color: 'orange', count: reviewPages.length },
          ]}
        />
      )}
      <div className="min-h-0 flex-1">
        {mode === 'review' ? <PageReviewCompare doc={doc} reviewPages={reviewPages} /> : <ChunksCompare doc={doc} />}
      </div>
    </div>
  );
}
