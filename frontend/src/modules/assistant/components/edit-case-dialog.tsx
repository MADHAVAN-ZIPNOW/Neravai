import { useMemo, useState } from 'react';
import { usePaging } from '../../../hooks/use-paging';
import { Button } from '../../../ui/button';
import { Modal } from '../../../ui/modal';
import { PagerBar } from '../../../ui/pager';
import { FIELDS_PER_PAGE, LABELS, text } from '../labels';
import { initialDraft, sameValue, toChange } from '../lib/field-values';
import type { CaseChanges, CaseView, FieldView } from '../types';
import { FieldInput } from './field-input';

interface EditCaseDialogProps {
  view: CaseView;
  saving: boolean;
  error: string | null;
  onSave: (changes: CaseChanges) => Promise<boolean>;
  onClose: () => void;
}

function coreFields(view: CaseView): FieldView[] {
  const base = { required: false, missing: false, options: [] as string[], group: 'form' as const };
  return [
    { ...base, key: 'petition_type', label_en: 'Petition type (code)', label_ta: 'மனு வகை', type: 'text', value: view.petition_type },
    { ...base, key: 'jurisdiction', label_en: 'Jurisdiction (state)', label_ta: 'அதிகார வரம்பு', type: 'text', value: view.jurisdiction },
    { ...base, key: 'language', label_en: 'Language', label_ta: 'மொழி', type: 'enum', options: ['tamil', 'english'], value: view.language },
  ];
}

/** Rows (children, documents) get a page each; other fields are grouped four to a page. Nothing scrolls. */
function toPages(fields: FieldView[]): FieldView[][] {
  const pages: FieldView[][] = [];
  let group: FieldView[] = [];
  fields.forEach((field) => {
    if (field.key === 'children' || field.key === 'documents') {
      if (group.length) pages.push(group);
      group = [];
      pages.push([field]);
    } else {
      group.push(field);
      if (group.length === FIELDS_PER_PAGE) {
        pages.push(group);
        group = [];
      }
    }
  });
  if (group.length) pages.push(group);
  return pages;
}

export function EditCaseDialog({ view, saving, error, onSave, onClose }: EditCaseDialogProps) {
  const fields = useMemo(() => [...coreFields(view), ...view.fields], [view]);
  const initial = useMemo(() => Object.fromEntries(fields.map((f) => [f.key, initialDraft(f)])), [fields]);
  const [draft, setDraft] = useState<Record<string, unknown>>(initial);
  const pages = useMemo(() => toPages(fields), [fields]);
  const paging = usePaging(pages.length, 1);

  const changes = useMemo(() => {
    const out: CaseChanges = {};
    fields.forEach((field) => {
      const next = toChange(field, draft[field.key]);
      if (!sameValue(next, toChange(field, initial[field.key]))) out[field.key] = next;
    });
    return out;
  }, [fields, draft, initial]);
  const changed = Object.keys(changes).length;

  const save = async () => {
    if (changed === 0) return onClose();
    if (await onSave(changes)) onClose();
    return undefined;
  };

  return (
    <Modal title={text(LABELS.editCase)} onClose={onClose}>
      <div className="flex h-full min-h-0 flex-col">
        <div className="min-h-0 flex-1 space-y-3 overflow-hidden">
          {(pages[paging.page - 1] ?? []).map((field) => (
            <FieldInput key={field.key} field={field} draft={draft[field.key]} onChange={(value) => setDraft((d) => ({ ...d, [field.key]: value }))} />
          ))}
        </div>
        {error && (
          <p role="alert" className="line-clamp-2 shrink-0 break-words rounded bg-red-50 p-2 text-sm text-red-800" title={error}>
            {error}
          </p>
        )}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
          <PagerBar page={paging.page} pageCount={paging.pageCount} label="Section" onChange={paging.setPage} />
          <div className="flex gap-2">
            <Button variant="secondary" onClick={onClose} disabled={saving}>
              {text(LABELS.cancel)}
            </Button>
            <Button onClick={() => void save()} disabled={saving || changed === 0}>
              {text(LABELS.save)} ({changed})
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
