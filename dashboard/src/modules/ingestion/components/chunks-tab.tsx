import { useEffect, useState } from 'react';
import { useElementSize } from '../../../hooks/use-element-size';
import { useLiveData } from '../../../hooks/use-live-data';
import { PagerBar } from '../../../ui/pager';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { ChunkRow, Paged } from '../services/ingestion-types';
import { CHUNK_CARD_HEIGHT, ChunkCard, ChunkModal } from './chunk-card';

const GAP = 12;

function columnCount(width: number): number {
  if (width >= 1000) return 3;
  if (width >= 640) return 2;
  return 1;
}

async function loadChunks(id: number, pageSize: number, page: number): Promise<Paged<ChunkRow> | null> {
  if (pageSize === 0) return null;
  return ingestionApi.documentChunks(id, { limit: pageSize, offset: (page - 1) * pageSize });
}

/** As many chunk cards as fit the area (columns x rows); the rest via Prev/Next. */
export function ChunksTab({ id }: { id: number }) {
  const area = useElementSize<HTMLDivElement>();
  const columns = columnCount(area.width);
  const rows = area.height > 0 ? Math.max(1, Math.floor((area.height + GAP) / (CHUNK_CARD_HEIGHT + GAP))) : 0;
  const pageSize = columns * rows;
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<ChunkRow | null>(null);
  const chunks = useLiveData(() => loadChunks(id, pageSize, page), [id, page, pageSize]);
  const total = chunks.data?.total ?? 0;
  const pageCount = pageSize > 0 ? Math.max(1, Math.ceil(total / pageSize)) : 1;

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  const items = chunks.data?.items ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden">
        {(pageSize === 0 || (chunks.loading && !chunks.data)) && <LoadingView />}
        {chunks.error && !chunks.data && <ErrorView message={chunks.error} onRetry={chunks.reload} />}
        {chunks.data && items.length === 0 && <EmptyView title="No chunks yet" />}
        {chunks.data && items.length > 0 && (
          <div
            className="grid"
            style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gridAutoRows: CHUNK_CARD_HEIGHT, gap: GAP }}
          >
            {items.map((chunk) => (
              <ChunkCard key={chunk.id} chunk={chunk} onOpen={() => setSelected(chunk)} />
            ))}
          </div>
        )}
      </div>
      <PagerBar page={Math.min(page, pageCount)} pageCount={pageCount} total={total} onChange={setPage} />
      {selected && <ChunkModal chunk={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
