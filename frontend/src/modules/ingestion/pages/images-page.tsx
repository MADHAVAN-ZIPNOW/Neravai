import { useEffect, useState } from 'react';
import { useElementSize } from '../../../hooks/use-element-size';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatNumber } from '../../../lib/format';
import { Button } from '../../../ui/button';
import { Card } from '../../../ui/card';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PagerBar } from '../../../ui/pager';
import { PageHeader } from '../../../ui/page-header';
import { SubTabs } from '../../../ui/sub-tabs';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { ActionNotice } from '../components/action-notice';
import { IMAGE_CARD_HEIGHT, ImageCard } from '../components/image-card';
import { ImageViewerModal } from '../components/image-viewer-modal';
import { useImageActions } from '../hooks/use-image-actions';
import { ingestionApi } from '../services/ingestion-api';
import type { ImageStatus } from '../services/ingestion-types';

const GAP = 12;
const CARD_MIN_WIDTH = 200;

function columnCount(width: number): number {
  return Math.max(1, Math.floor((width + GAP) / (CARD_MIN_WIDTH + GAP)));
}

/** Photos and ID cards the pipeline held back: look at each one, then OK (send to pipeline) or Not OK (set aside). */
export function ImagesPage() {
  const { isAdmin } = useRole();
  const area = useElementSize<HTMLDivElement>();
  const [status, setStatus] = useState<ImageStatus>('waiting');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [viewing, setViewing] = useState<number | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const rows = area.height > 0 ? Math.max(1, Math.floor((area.height + GAP) / (IMAGE_CARD_HEIGHT + GAP))) : 0;
  const columns = columnCount(area.width);
  const pageSize = columns * rows;
  const list = useLiveData(
    () => (pageSize === 0 ? Promise.resolve(null) : ingestionApi.images({ status, limit: pageSize, offset: (page - 1) * pageSize })),
    [status, page, pageSize],
  );
  const actions = useImageActions(() => {
    setSelected(new Set());
    setViewing(null);
    list.reload();
  });
  const data = list.data;
  const items = data?.items ?? [];
  const pageCount = pageSize > 0 && data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;
  const waitingCount = data?.waiting ?? 0;
  const chosen = [...selected];

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  function toggle(path: string) {
    const next = new Set(selected);
    if (next.has(path)) next.delete(path);
    else next.add(path);
    setSelected(next);
  }

  const ok = (paths: string[]) => actions.run('Sent to the pipeline', () => ingestionApi.imagesOk(paths));
  const notOk = (paths: string[]) => actions.run('Set aside', () => ingestionApi.imagesNotOk(paths));
  const putBack = (paths: string[]) => actions.run('Put back', () => ingestionApi.imagesPutBack(paths));
  const current = viewing !== null ? items[viewing] : undefined;

  return (
    <div className="flex h-full min-h-[34rem] flex-col gap-2">
      <PageHeader title="Images" subtitle="Photos and ID cards are held here. OK sends one to the pipeline; Not OK sets it aside." />
      <ActionNotice notice={actions.notice} onDismiss={actions.dismissNotice} />
      <SubTabs
        label="Image groups"
        value={status}
        onChange={(next) => { setStatus(next); setPage(1); setSelected(new Set()); }}
        tabs={[
          { id: 'waiting', label: 'Waiting for a decision', color: 'cyan', count: data?.waiting },
          { id: 'rejected', label: 'Not OK (set aside)', color: 'rose', count: data?.rejected },
        ]}
      />
      {isAdmin && (
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={items.length === 0} onClick={() => setSelected(new Set(items.map((item) => item.path)))}>Select this page</Button>
          <Button variant="secondary" disabled={chosen.length === 0} onClick={() => setSelected(new Set())}>Clear ({chosen.length})</Button>
          {status === 'waiting' ? (
            <>
              <Button disabled={chosen.length === 0 || actions.busy} onClick={() => ok(chosen)}>OK selected</Button>
              <Button variant="danger" disabled={chosen.length === 0 || actions.busy} onClick={() => notOk(chosen)}>Not OK selected</Button>
              <Button variant="secondary" disabled={waitingCount === 0 || actions.busy} onClick={() => setConfirmAll(true)}>OK all {formatNumber(waitingCount)}</Button>
            </>
          ) : (
            <Button disabled={chosen.length === 0 || actions.busy} onClick={() => putBack(chosen)}>Put back selected</Button>
          )}
        </div>
      )}
      {data && <p className="shrink-0 text-xs text-slate-600">Files are in <span className="font-mono">{data.folder}</span>. Delete the ones you do not want there.</p>}
      <div className="min-h-0 flex-1">
        <Card fill>
          <div className="flex h-full min-h-0 flex-col">
            <div ref={area.ref} className="min-h-0 flex-1 overflow-hidden">
              {(pageSize === 0 || (list.loading && !data)) && <LoadingView />}
              {list.error && !data && <ErrorView message={list.error} onRetry={list.reload} />}
              {data && items.length === 0 && <EmptyView title={status === 'waiting' ? 'No images waiting' : 'Nothing set aside'} hint="Photos and ID cards dropped into the pipeline stop here first." />}
              {data && items.length > 0 && (
                <div className="grid" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gridAutoRows: IMAGE_CARD_HEIGHT, gap: GAP }}>
                  {items.map((image, index) => (
                    <ImageCard
                      key={image.path}
                      image={image}
                      status={status}
                      selected={selected.has(image.path)}
                      canDecide={isAdmin}
                      busy={actions.busy}
                      onToggle={() => toggle(image.path)}
                      onOpen={() => setViewing(index)}
                      onOk={() => ok([image.path])}
                      onNotOk={() => notOk([image.path])}
                      onPutBack={() => putBack([image.path])}
                    />
                  ))}
                </div>
              )}
            </div>
            <PagerBar label="Page" page={Math.min(page, pageCount)} pageCount={pageCount} total={data?.total ?? 0} onChange={setPage} />
          </div>
        </Card>
      </div>
      {current && viewing !== null && (
        <ImageViewerModal
          image={current}
          status={status}
          position={viewing + 1}
          total={items.length}
          canDecide={isAdmin}
          busy={actions.busy}
          onPrev={() => setViewing(viewing - 1)}
          onNext={() => setViewing(viewing + 1)}
          onOk={() => ok([current.path])}
          onNotOk={() => notOk([current.path])}
          onPutBack={() => putBack([current.path])}
          onClose={() => setViewing(null)}
        />
      )}
      {confirmAll && (
        <ConfirmDialog
          title="Send every waiting image to the pipeline?"
          message={`All ${formatNumber(waitingCount)} waiting images will be read and could become searchable. Use Not OK first on any photo or ID card that must not be.`}
          confirmLabel="OK all"
          confirmVariant="primary"
          busy={actions.busy}
          onConfirm={async () => { await actions.run('Sent to the pipeline', () => ingestionApi.imagesOkAll()); setConfirmAll(false); }}
          onCancel={() => setConfirmAll(false)}
        />
      )}
    </div>
  );
}
