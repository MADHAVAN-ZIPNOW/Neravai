import { Button } from '../../../ui/button';
import { PagedList } from '../../../ui/paged-list';
import { EmptyView } from '../../../ui/view-states';
import { both, CHECK_ROW_HEIGHT, LABELS } from '../labels';
import type { CaseView, FieldView } from '../types';
import { TemplatePicker } from './template-picker';

interface CasePanelProps {
  view: CaseView;
  busy: boolean;
  onPickTemplate: (templateId: number) => void;
  /** Asks the chat for another version or variant of the same petition; the details already given are kept. */
  onChangeTemplate: () => void;
  onEdit: () => void;
  onOpenAdvanced: () => void;
}

function Summary({ view }: { view: CaseView }) {
  const rows: Array<[string, string | null]> = [
    ['Petition type', view.petition_type],
    ['Jurisdiction', view.jurisdiction],
    ['Language', view.language],
  ];
  return (
    <dl className="shrink-0 space-y-1 border-b border-slate-200 pb-3 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-2">
          <dt className="shrink-0 text-slate-500">{label}</dt>
          <dd className={`min-w-0 truncate font-medium ${value ? 'text-slate-900' : 'text-rose-700'}`}>{value ?? 'missing'}</dd>
        </div>
      ))}
    </dl>
  );
}

function MissingRow({ field }: { field: FieldView }) {
  return (
    <div className="flex h-full items-center gap-2 px-1">
      <span aria-hidden="true" className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-rose-100 text-xs font-bold text-rose-800">
        !
      </span>
      <span className="min-w-0">
        <span lang="ta" className="block truncate text-sm font-medium text-slate-900">
          {field.label_ta}
        </span>
        <span className="block truncate text-xs text-slate-600">{field.label_en}</span>
      </span>
    </div>
  );
}

/** Right-hand panel: what the assistant understood, and the details still missing (Tamil first). */
export function CasePanel({ view, busy, onPickTemplate, onChangeTemplate, onEdit, onOpenAdvanced }: CasePanelProps) {
  const chooseTemplate = view.template === null;
  const chatMissing = view.fields.filter((field) => field.group === 'chat' && field.missing);
  const formMissing = view.fields.filter((field) => field.group === 'form' && field.missing);
  return (
    <aside aria-label={LABELS.caseDetails.en} className="flex h-full min-h-0 flex-col rounded-lg border border-slate-200 bg-white p-3">
      <h2 className="shrink-0 pb-2 text-base font-semibold text-slate-900">{both(LABELS.caseDetails)}</h2>
      <Summary view={view} />
      {!chooseTemplate && (
        <Button variant="secondary" onClick={onChangeTemplate} disabled={busy} className="mt-2 shrink-0">
          {both(LABELS.changeTemplate)}
        </Button>
      )}
      <div className="min-h-0 flex-1 pt-2">
        {chooseTemplate ? (
          view.template_options.length > 0 || view.status === 'no_template' || view.status === 'template_choice_needed' ? (
            <TemplatePicker options={view.template_options} disabled={busy} onPick={onPickTemplate} />
          ) : (
            <EmptyView title={both(LABELS.noTemplate)} hint="Give the petition type, state and language." />
          )
        ) : (
          <div className="flex h-full min-h-0 flex-col">
            <p lang="ta" className="shrink-0 pb-1 text-sm font-semibold text-slate-900">
              {LABELS.missingDetails.ta} · {LABELS.missingDetails.en} ({chatMissing.length})
            </p>
            {view.date_problems.length > 0 && (
              <p role="alert" className="shrink-0 rounded bg-amber-50 p-2 text-xs text-amber-900">
                {view.date_problems.join('; ')}
              </p>
            )}
            <div className="min-h-0 flex-1">
              <PagedList
                items={chatMissing}
                itemHeight={CHECK_ROW_HEIGHT}
                rowKey={(field) => field.key}
                empty={<EmptyView title={both(LABELS.allChatDone)} />}
                renderItem={(field) => <MissingRow field={field} />}
              />
            </div>
            {formMissing.length > 0 && (
              <div className="mt-2 shrink-0 rounded-md bg-slate-50 p-2 text-xs text-slate-700">
                <p>
                  {formMissing.length} more detail{formMissing.length === 1 ? '' : 's'} to fill in{' '}
                  <span lang="ta">· {LABELS.editCase.ta}</span> (court city, counsel details, court fee, documents…)
                </p>
                <Button variant="secondary" onClick={onEdit} disabled={busy} className="mt-1 w-full">
                  {LABELS.editCase.en}
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
      <Button variant="secondary" onClick={onOpenAdvanced} className="mt-2 shrink-0">
        {both(LABELS.advanced)}
      </Button>
    </aside>
  );
}
