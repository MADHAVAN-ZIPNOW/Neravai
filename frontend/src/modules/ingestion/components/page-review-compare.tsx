import { useState } from 'react';
import { useRole } from '../../../hooks/role';
import { useLiveData } from '../../../hooks/use-live-data';
import { formatPercent } from '../../../lib/format';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { PagerBar } from '../../../ui/pager';
import { StatusBadge } from '../../../ui/status-badge';
import { EmptyView } from '../../../ui/view-states';
import { usePageReview } from '../hooks/use-page-review';
import { ingestionApi } from '../services/ingestion-api';
import type { DocumentDetail, OcrPage, PageRow } from '../services/ingestion-types';
import { FitText } from './fit-text';
import { OriginalViewer, hasPdfView } from './original-viewer';
import { ReviewActions, confirmCopy } from './review-queue';

/** Pages the pipeline held back from the vector DB (or flagged) until a person decides. */
export function needsReview(page: PageRow): boolean {
  return ['NEEDS_REVIEW', 'REVIEW', 'OCR_FAILED'].includes(page.ocr_status ?? '') || page.table_status === 'TABLE_NEEDS_REVIEW';
}

const LEGACY_FONT_HINT =
  'Looks like old-style Tamil font text (letters and ; : [ ] mixed together). Do not approve it: it would be searchable as gibberish. Re-OCR rarely fixes this.';

function Choices() {
  return (
    <ul className="shrink-0 space-y-0.5 rounded-md bg-slate-50 p-2 text-xs text-slate-700">
      <li><b>Approve &amp; Index</b>: the text on the left is good enough. It becomes chunks and vectors, so it is searchable.</li>
      <li><b>Reject</b>: junk, blank or unreadable. It stays out of the vector DB for good.</li>
      <li><b>Re-OCR</b>: read the page again at 400 or 600 dpi, then check it again.</li>
    </ul>
  );
}

function PageFacts({ page }: { page: PageRow }) {
  const reason = page.review_reason ?? (page.table_status === 'TABLE_NEEDS_REVIEW' ? 'Table could not be read with confidence' : null);
  return (
    <div className="shrink-0 space-y-1 text-xs text-slate-700">
      <p className="flex flex-wrap items-center gap-2">
        <StatusBadge status={page.ocr_status} />
        {page.table_status === 'TABLE_NEEDS_REVIEW' && <StatusBadge status={page.table_status} />}
        <span>OCR confidence {formatPercent(page.ocr_confidence)}</span>
      </p>
      {reason && <p className="line-clamp-2 break-words" title={reason}>Why: {reason}</p>}
      {page.review_reason?.startsWith('SCRIPT_SANITY') && <p className="rounded bg-amber-100 px-2 py-1 font-medium text-amber-900">{LEGACY_FONT_HINT}</p>}
    </div>
  );
}

interface PageReviewCompareProps {
  doc: DocumentDetail;
  reviewPages: PageRow[];
}

/** The page as the file shows it, beside the text the pipeline read from it, with the decision buttons. */
export function PageReviewCompare({ doc, reviewPages }: PageReviewCompareProps) {
  const { isAdmin } = useRole();
  const review = usePageReview();
  const [position, setPosition] = useState(1);
  const page = reviewPages[Math.min(position, reviewPages.length) - 1];
  const text = useLiveData(() => (page ? ingestionApi.documentPageText(doc.id, page.page_number) : Promise.resolve(null)), [doc.id, page?.page_number]);
  if (!page) return <EmptyView title="No pages need review" />;
  const asOcrPage: OcrPage = {
    document_id: doc.id,
    file_name: doc.file_name,
    page_number: page.page_number,
    ocr_confidence: page.ocr_confidence,
    ocr_status: page.ocr_status,
    review_reason: page.review_reason,
    table_status: page.table_status,
  };
  const copy = review.pending ? confirmCopy(review.pending) : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="grid min-h-0 flex-1 gap-4 md:grid-cols-2">
        <div className="min-h-0 overflow-hidden">
          {hasPdfView(doc.file_type) ? <OriginalViewer id={doc.id} page={page.page_number} /> : <EmptyView title="The original cannot be shown for this file type" hint="Use the extracted text on the right." />}
        </div>
        <div className="flex min-h-0 flex-col gap-2">
          <h3 className="shrink-0 text-sm font-semibold text-slate-900">Page {page.page_number} of {doc.page_count ?? '?'}: extracted text</h3>
          <PageFacts page={page} />
          <div className="min-h-0 flex-1 overflow-hidden rounded-md border border-slate-200 p-3">
            <FitText text={text.data?.text || '(no text was read from this page)'} />
          </div>
          <Choices />
          {isAdmin ? (
            <ReviewActions page={asOcrPage} disabled={review.busy} onAction={review.request} />
          ) : (
            <p className="shrink-0 text-xs text-slate-600">Deciding needs the admin role.</p>
          )}
          {review.error && <p role="alert" className="shrink-0 text-xs text-red-700">{review.error}</p>}
        </div>
      </div>
      <PagerBar label="Page to review" page={Math.min(position, reviewPages.length)} pageCount={reviewPages.length} onChange={setPosition} />
      {review.pending && copy && (
        <ConfirmDialog
          title={copy.title}
          message={copy.message}
          confirmLabel={copy.label}
          confirmVariant={copy.danger ? 'danger' : 'primary'}
          busy={review.busy}
          onConfirm={review.confirm}
          onCancel={review.cancel}
        />
      )}
    </div>
  );
}
