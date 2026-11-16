import { childRowsOf, documentRowsOf, textOf } from '../lib/field-values';
import { getUiLanguage } from '../../../hooks/ui-language';
import { LABELS, text } from '../labels';
import type { FieldView } from '../types';
import { ChildrenEditor, DocumentsEditor } from './rows-editor';

interface FieldInputProps {
  field: FieldView;
  draft: unknown;
  onChange: (value: unknown) => void;
}

const BASE = 'w-full rounded-md border border-slate-300 px-3 text-sm focus:border-blue-700';
const LONG_TYPES = ['rich_text', 'ai_generated', 'address'];

/** One field of the edit form. Rows (children, documents) get their own editors. */
export function FieldInput({ field, draft, onChange }: FieldInputProps) {
  const id = `edit-${field.key}`;
  const label = (
    <label htmlFor={id} className="mb-1 block text-sm font-medium text-slate-900">
      {getUiLanguage() === 'ta' ? field.label_ta : field.label_en}
      {field.required && <span aria-hidden="true" className="text-rose-700"> *</span>}
    </label>
  );
  let control: React.ReactNode;
  if (field.key === 'children') {
    control = <ChildrenEditor rows={childRowsOf(draft)} onChange={onChange} />;
  } else if (field.key === 'documents') {
    control = <DocumentsEditor rows={documentRowsOf(draft)} onChange={onChange} />;
  } else if (field.type === 'boolean') {
    control = (
      <select id={id} className={`${BASE} min-h-11`} value={textOf(draft)} onChange={(e) => onChange(e.target.value)}>
        <option value="">{text(LABELS.notSet)}</option>
        <option value="true">{text(LABELS.yes)}</option>
        <option value="false">{text(LABELS.no)}</option>
      </select>
    );
  } else if (field.type === 'enum') {
    control = (
      <select id={id} className={`${BASE} min-h-11`} value={textOf(draft)} onChange={(e) => onChange(e.target.value)}>
        <option value="">{text(LABELS.notSet)}</option>
        {field.options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    );
  } else if (LONG_TYPES.includes(field.type)) {
    control = <textarea id={id} rows={2} lang="ta" className={`${BASE} h-16 resize-none py-2 leading-6`} value={textOf(draft)} onChange={(e) => onChange(e.target.value)} />;
  } else {
    const type = field.type === 'date' ? 'date' : field.type === 'number' ? 'number' : 'text';
    control = <input id={id} type={type} lang="ta" className={`${BASE} min-h-11`} value={textOf(draft)} onChange={(e) => onChange(e.target.value)} />;
  }
  return (
    <div>
      {label}
      {control}
    </div>
  );
}
