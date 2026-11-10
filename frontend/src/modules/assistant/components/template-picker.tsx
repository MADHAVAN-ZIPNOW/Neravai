import { Button } from '../../../ui/button';
import { PagedList } from '../../../ui/paged-list';
import { EmptyView } from '../../../ui/view-states';
import { both, LABELS, OPTION_ROW_HEIGHT } from '../labels';
import type { TemplateSummary } from '../types';

interface TemplatePickerProps {
  options: TemplateSummary[];
  disabled: boolean;
  onPick: (templateId: number) => void;
}

/** Shown when several templates fit, or none did: the lawyer picks one. Templates are uploaded by an admin. */
export function TemplatePicker({ options, disabled, onPick }: TemplatePickerProps) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <p className="shrink-0 pb-2 text-sm font-semibold text-slate-900">{both(LABELS.chooseTemplate)}</p>
      <div className="min-h-0 flex-1">
        <PagedList
          items={options}
          itemHeight={OPTION_ROW_HEIGHT}
          rowKey={(option) => option.template_id}
          empty={
            <EmptyView
              title="No template is available."
              hint="Ask an administrator to upload one (POST /api/templates)."
            />
          }
          renderItem={(option) => (
            <div className="flex h-full items-center justify-between gap-2 px-1">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-900">
                  {option.template_name} v{option.version}
                </p>
                <p className="truncate text-xs text-slate-600">
                  {option.language} · {option.jurisdiction}
                </p>
              </div>
              <Button variant="secondary" disabled={disabled} onClick={() => onPick(option.template_id)}>
                {LABELS.useTemplate.en}
              </Button>
            </div>
          )}
        />
      </div>
    </div>
  );
}
