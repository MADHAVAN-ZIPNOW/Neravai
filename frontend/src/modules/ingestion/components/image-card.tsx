import { Button } from '../../../ui/button';
import type { ImageItem, ImageStatus } from '../services/ingestion-types';
import { ImageThumb } from './image-thumb';

/** Fixed height (px): the page works out how many cards fit from this. */
export const IMAGE_CARD_HEIGHT = 236;

function sizeText(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

interface ImageCardProps {
  image: ImageItem;
  status: ImageStatus;
  selected: boolean;
  canDecide: boolean;
  busy: boolean;
  onToggle: () => void;
  onOpen: () => void;
  onOk: () => void;
  onNotOk: () => void;
  onPutBack: () => void;
}

export function ImageCard({ image, status, selected, canDecide, busy, onToggle, onOpen, onOk, onNotOk, onPutBack }: ImageCardProps) {
  return (
    <article className={`flex h-full flex-col overflow-hidden rounded-md border bg-white ${selected ? 'border-blue-600 ring-2 ring-blue-200' : 'border-slate-200'}`}>
      <button type="button" onClick={onOpen} aria-label={`View ${image.name}`} className="h-32 shrink-0 overflow-hidden bg-slate-100">
        <ImageThumb path={image.path} status={status} alt={image.name} />
      </button>
      {canDecide && (
        <label className="flex min-h-11 shrink-0 items-center gap-2 px-2 text-xs text-slate-800">
          <input type="checkbox" checked={selected} onChange={onToggle} className="h-4 w-4" />
          <span className="min-w-0 truncate font-medium" title={image.path}>{image.name}</span>
        </label>
      )}
      {!canDecide && <p className="truncate px-2 pt-2 text-xs font-medium text-slate-800" title={image.path}>{image.name}</p>}
      <p className="px-2 text-xs text-slate-500">{sizeText(image.size_bytes)}</p>
      {canDecide && (
        <div className="mt-auto flex gap-1 p-2">
          {status === 'waiting' ? (
            <>
              <Button variant="danger" className="flex-1 px-2" disabled={busy} onClick={onNotOk}>Not OK</Button>
              <Button className="flex-1 px-2" disabled={busy} onClick={onOk}>OK</Button>
            </>
          ) : (
            <Button variant="secondary" className="flex-1" disabled={busy} onClick={onPutBack}>Put back</Button>
          )}
        </div>
      )}
    </article>
  );
}
