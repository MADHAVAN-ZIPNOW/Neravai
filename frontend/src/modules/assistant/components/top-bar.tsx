import { Button } from '../../../ui/button';
import { text, LABELS } from '../labels';
import type { Busy } from '../hooks/use-chat';
import type { CaseView } from '../types';

interface TopBarProps {
  view: CaseView | null;
  busy: Busy;
  onEdit: () => void;
}

/** Selected template on the left; Edit on the right (the other actions live in the case card). */
export function TopBar({ view, busy, onEdit }: TopBarProps) {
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
            {isDraft && <p className="truncate text-xs font-semibold text-amber-800">{text(LABELS.draftTemplate)}</p>}
          </>
        ) : (
          <p className="truncate text-sm text-slate-600">{text(LABELS.noTemplate)}</p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={onEdit} disabled={working || !view} title={text(LABELS.editCase)}>
          {text(LABELS.editCase)}
        </Button>
      </div>
    </header>
  );
}
