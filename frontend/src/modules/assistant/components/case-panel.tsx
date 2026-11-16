import { getUiLanguage } from '../../../hooks/ui-language';
import { Button } from '../../../ui/button';
import { PagedList } from '../../../ui/paged-list';
import { EmptyView } from '../../../ui/view-states';
import { CHECK_ROW_HEIGHT, LABELS, text } from '../labels';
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
  onGenerate: () => void;
  onDownload: () => void;
  onDownloadPdf: () => void;
  onClear: () => void;
}

function Summary({ view }: { view: CaseView }) {
  const rows: Array<[string, string | null]> = [
    [text(LABELS.petitionType), view.petition_type],
    [text(LABELS.jurisdiction), view.jurisdiction],
    [text(LABELS.language), view.language],
  ];
  return (
    <dl className="shrink-0 space-y-1 border-b border-slate-200 pb-3 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-2">
          <dt className="shrink-0 text-slate-500">{label}</dt>
          <dd className={`min-w-0 truncate font-medium ${value ? 'text-slate-900' : 'text-rose-700'}`}>{value ?? text(LABELS.missing)}</dd>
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
        <span lang={getUiLanguage()} className="block truncate text-sm font-medium text-slate-900">
          {getUiLanguage() === 'ta' ? field.label_ta : field.label_en}
        </span>
      </span>
    </div>
  );
}

/** Right-hand panel: what the assistant understood, and the details still missing (Tamil first). */
export function CasePanel({ view, busy, onPickTemplate, onChangeTemplate, onEdit, onOpenAdvanced, onGenerate, onDownload, onDownloadPdf, onClear }: CasePanelProps) {
  const chooseTemplate = view.template === null;
  const chatMissing = view.fields.filter((field) => field.group === 'chat' && field.missing);
  const formMissing = view.fields.filter((field) => field.group === 'form' && field.missing);
  return (
    <aside aria-label={text(LABELS.caseDetails)} className="flex h-full min-h-0 flex-col rounded-lg border border-slate-200 bg-white p-3">
      <h2 className="shrink-0 pb-2 text-base font-semibold text-slate-900">{text(LABELS.caseDetails)}</h2>
      <Summary view={view} />
      {!chooseTemplate && (
        <Button variant="secondary" onClick={onChangeTemplate} disabled={busy} className="mt-2 shrink-0">
          {text(LABELS.changeTemplate)}
        </Button>
      )}
      <div className="min-h-0 flex-1 pt-2">
        {chooseTemplate ? (
          view.template_options.length > 0 || view.status === 'no_template' || view.status === 'template_choice_needed' ? (
            <TemplatePicker options={view.template_options} disabled={busy} onPick={onPickTemplate} />
          ) : (
            <EmptyView title={text(LABELS.noTemplate)} hint={text(LABELS.giveDetails)} />
          )
        ) : (
          <div className="flex h-full min-h-0 flex-col">
            <p className="shrink-0 pb-1 text-sm font-semibold text-slate-900">
              {text(LABELS.missingDetails)} ({chatMissing.length})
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
                empty={<EmptyView title={text(LABELS.allChatDone)} />}
                renderItem={(field) => <MissingRow field={field} />}
              />
            </div>
            {formMissing.length > 0 && (
              <div className="mt-2 shrink-0 rounded-md bg-slate-50 p-2 text-xs text-slate-700">
                <p>
                  {getUiLanguage() === 'ta'
                    ? `நிரப்ப வேண்டிய கூடுதல் விவரங்கள்: ${formMissing.length}`
                    : `${formMissing.length} more detail${formMissing.length === 1 ? '' : 's'} to fill in`}{' '}
                  ({text(LABELS.moreDetails)})
                </p>
                <Button variant="secondary" onClick={onEdit} disabled={busy} className="mt-1 w-full">
                  {text(LABELS.editCase)}
                </Button>
              </div>
            )}
          </div>
        )}
      </div>
      <div className="mt-2 flex shrink-0 flex-col gap-2">
        {view.can_generate && (
          <Button onClick={onGenerate} disabled={busy} title={text(LABELS.generate)}>
            {text(LABELS.generate)}
          </Button>
        )}
        {view.can_generate && view.latest_document_id && (
          <div className="grid grid-cols-2 gap-2">
            <Button variant="secondary" onClick={onDownload} disabled={busy} title={text(LABELS.download)}>
              {text(LABELS.download)}
            </Button>
            <Button variant="secondary" onClick={onDownloadPdf} disabled={busy} title={text(LABELS.downloadPdf)}>
              {text(LABELS.downloadPdf)}
            </Button>
          </div>
        )}
        <Button variant="danger" onClick={onClear} disabled={busy} title={text(LABELS.clearChat)}>
          {text(LABELS.clearChat)}
        </Button>
      </div>
      <Button variant="secondary" onClick={onOpenAdvanced} className="mt-2 shrink-0">
        {text(LABELS.advanced)}
      </Button>
    </aside>
  );
}
