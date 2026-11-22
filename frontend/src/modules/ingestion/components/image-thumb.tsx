import { useEffect, useState } from 'react';
import { ingestionApi } from '../services/ingestion-api';
import type { ImageStatus } from '../services/ingestion-types';

interface ImageThumbProps {
  path: string;
  status: ImageStatus;
  alt: string;
}

/** A small preview, fetched with the login header (an <img> tag cannot send it) and freed when it goes away. */
export function ImageThumb({ path, status, alt }: ImageThumbProps) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    setUrl(null);
    setFailed(false);
    ingestionApi
      .imageThumbnail(path, status)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path, status]);

  if (failed) return <div className="flex h-full items-center justify-center px-2 text-center text-xs text-slate-500">Cannot preview this file</div>;
  if (!url) return <div className="fluent-skeleton h-full rounded-none" aria-label="Loading preview" />;
  return <img src={url} alt={alt} className="h-full w-full object-cover" />;
}
