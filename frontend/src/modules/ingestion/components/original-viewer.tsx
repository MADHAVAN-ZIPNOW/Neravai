import { useEffect, useState } from 'react';
import { errorMessage } from '../../../lib/api-client';
import { ErrorView, LoadingView } from '../../../ui/view-states';
import { ingestionApi } from '../services/ingestion-api';

/** File types the pipeline turns into a PDF (the original itself, or a conversion) that can be shown page by page. */
const PDF_VIEWABLE_TYPES = new Set(['pdf', 'image', 'docx', 'doc', 'odt', 'pptx', 'ppt', 'rtf']);

export function hasPdfView(fileType: string): boolean {
  return PDF_VIEWABLE_TYPES.has(fileType);
}

/** Fetches the document's PDF with the login header and shows it from a temporary blob URL, at the given page. */
export function OriginalViewer({ id, page }: { id: number; page: number }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    setUrl(null);
    setError(null);
    ingestionApi
      .documentViewer(id)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(errorMessage(caught));
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id]);

  if (error) return <ErrorView message={error} />;
  if (!url) return <LoadingView label="Loading document…" />;
  return (
    <iframe key={page} title="Original document" src={`${url}#page=${page}`} className="h-full w-full rounded-md border border-slate-200" />
  );
}
