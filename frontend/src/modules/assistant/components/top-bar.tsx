import { Button } from '../../../ui/button';
import { both, LABELS } from '../labels';
import type { Busy } from '../hooks/use-chat';
import type { CaseView } from '../types';

interface TopBarProps {
  view: CaseView | null;
  busy: Busy;
  onNew: () => void;
  onGenerate: () => void;
  onDownload: () => void;
  onDownloadPdf: () => void;
  onClear: () => void;
  onEdit: () => void;
}

/** Selected template on the left; the five actions on the right. */
export function TopBar({ view, busy, onNew, onGenerate, onDownload, onDownloadPdf, onClear, onEdit }: TopBarProps) {
  const working = busy !== 'idle';
  const template = view?.template ?? null;
  const isDraft = view?.template_status !== undefined && view?.template_status !== null && view.template_status !== 'approved';
  return (
    <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
      <div className="min-w-0">
        {template ? (
          <>
            <p className="truncate text-sm font-semibold text-slate-900">
              {template.template_name} · v{template.version}
            </p>
            <p className="truncate text-xs text-slate-600">
              {template.jurisdiction} · {template.language}
            </p>
            {isDraft && <p className="truncate text-xs font-semibold text-amber-800">{both(LABELS.draftTemplate)}</p>}
          </>
        ) : (
          <p className="truncate text-sm text-slate-600">{both(LABELS.noTemplate)}</p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={onNew} disabled={working}>
          {LABELS.newChat.en}
        </Button>
        <Button onClick={onGenerate} disabled={working || !view?.can_generate} title={LABELS.generate.ta}>
          {LABELS.generate.en}
        </Button>
        <Button
          variant="secondary"
          onClick={onDownload}
          disabled={working || !view?.latest_document_id}
          title={LABELS.download.ta}
        >
          {LABELS.download.en}
        </Button>
        <Button
          variant="secondary"
          onClick={onDownloadPdf}
          disabled={working || !view?.latest_document_id}
          title={LABELS.downloadPdf.ta}
        >
          {LABELS.downloadPdf.en}
        </Button>
        <Button variant="secondary" onClick={onEdit} disabled={working || !view} title={LABELS.editCase.ta}>
          {LABELS.editCase.en}
        </Button>
        <Button variant="danger" onClick={onClear} disabled={working || !view} title={LABELS.clearChat.ta}>
          {LABELS.clearChat.en}
        </Button>
      </div>
    </header>
  );
}
