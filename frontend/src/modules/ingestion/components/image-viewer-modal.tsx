import { useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { Button } from '../../../ui/button';
import { Modal } from '../../../ui/modal';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';
import type { ImageItem, ImageStatus } from '../services/ingestion-types';

interface ImageViewerModalProps {
  image: ImageItem;
  status: ImageStatus;
  position: number;
  total: number;
  canDecide: boolean;
  busy: boolean;
  onPrev: () => void;
  onNext: () => void;
  onOk: () => void;
  onNotOk: () => void;
  onPutBack: () => void;
  onClose: () => void;
}

function FullImage({ image, status }: { image: ImageItem; status: ImageStatus }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    setUrl(null);
    setError(null);
    ingestionApi
      .imageFile(image.path, status)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch((caught: unknown) => !cancelled && setError(errorMessage(caught)));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [image.path, status]);

  if (error) return <ErrorView message={error} />;
  if (!url) return <LoadingView label="Loading image…" />;
  return <img src={url} alt={image.name} className="h-full w-full object-contain" />;
}

/** One image, large, with the decision buttons and Prev/Next to move through the page. */
export function ImageViewerModal(props: ImageViewerModalProps) {
  const { image, status, position, total, canDecide, busy } = props;
  return (
    <Modal title={image.name} onClose={props.onClose}>
      <div className="flex h-full min-h-0 flex-col gap-3">
        <div className="min-h-0 flex-1 overflow-hidden rounded-md bg-slate-100">
          <FullImage image={image} status={status} />
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
          <span className="text-sm text-slate-600">Image {position} of {total} on this page</span>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" disabled={position <= 1} onClick={props.onPrev}>Prev</Button>
            <Button variant="secondary" disabled={position >= total} onClick={props.onNext}>Next</Button>
            {canDecide && status === 'waiting' && (
              <>
                <Button variant="danger" disabled={busy} onClick={props.onNotOk}>Not OK</Button>
                <Button disabled={busy} onClick={props.onOk}>OK: send to pipeline</Button>
              </>
            )}
            {canDecide && status === 'rejected' && (
              <Button disabled={busy} onClick={props.onPutBack}>Put back</Button>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}
