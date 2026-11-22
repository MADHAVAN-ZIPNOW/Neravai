import { useState } from 'react';
import { Button } from '../../../ui/button';
import { PagedList } from '../../../ui/paged-list';
import { EmptyView } from '../../../ui/view-states';
import { text, LABELS, OPTION_ROW_HEIGHT } from '../labels';
import type { TemplateSummary } from '../types';

interface TemplatePickerProps {
  options: TemplateSummary[];
  disabled: boolean;
  onPick: (templateId: number) => void;
}

/** One row: variant label, description, language/jurisdiction and (when older ones exist) a version selector. */
function OptionRow({ option, disabled, onPick }: { option: TemplateSummary; disabled: boolean; onPick: (id: number) => void }) {
  const older = option.older_versions ?? [];
  const [chosenId, setChosenId] = useState<number>(option.template_id);
  const title = option.variant_label || option.template_name;

  return (
    <div className="flex h-full items-center justify-between gap-2 px-1">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-slate-900" title={title}>
          {title}
          {older.length === 0 && <span className="text-slate-600"> v{option.version}</span>}
        </p>
        {option.variant_description && (
          <p className="truncate text-xs text-slate-700" title={option.variant_description}>
            {option.variant_description}
          </p>
        )}
        <p className="truncate text-xs text-slate-600">
          {option.language} · {option.jurisdiction}
        </p>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {older.length > 0 && (
          <select
            aria-label="Template version"
            value={chosenId}
            onChange={(event) => setChosenId(Number(event.target.value))}
            className="min-h-11 rounded-md border border-slate-300 bg-white px-2 text-sm"
          >
            <option value={option.template_id}>v{option.version} (newest)</option>
            {older.map((item) => (
              <option key={item.template_id} value={item.template_id}>
                v{item.version}
              </option>
            ))}
          </select>
        )}
        <Button variant="secondary" disabled={disabled} onClick={() => onPick(chosenId)}>
          {text(LABELS.useTemplate)}
        </Button>
      </div>
    </div>
  );
}

/** Shown when several templates fit, or none did: the lawyer picks one. Templates are uploaded by an admin. */
export function TemplatePicker({ options, disabled, onPick }: TemplatePickerProps) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <p className="shrink-0 pb-2 text-sm font-semibold text-slate-900">{text(LABELS.chooseTemplate)}</p>
      <div className="min-h-0 flex-1">
        <PagedList
          items={options}
          itemHeight={OPTION_ROW_HEIGHT}
          rowKey={(option) => option.template_id}
          compact
          empty={
            <EmptyView
              title="No template is available."
              hint="Ask an administrator to upload one (POST /api/templates)."
            />
          }
          renderItem={(option) => <OptionRow option={option} disabled={disabled} onPick={onPick} />}
        />
      </div>
    </div>
  );
}
