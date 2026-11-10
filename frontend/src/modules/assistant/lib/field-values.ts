import type { ChildRow, DocumentRow, FieldView } from '../types';

export const EMPTY_CHILD: ChildRow = { name: '', date_of_birth: '', gender: '' };
export const EMPTY_DOCUMENT: DocumentRow = { serial_number: 1, document_date: null, document_name: '', document_type: 'original' };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function textOf(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  return '';
}

export function boolTextOf(value: unknown): string {
  return typeof value === 'boolean' ? String(value) : '';
}

export function childRowsOf(value: unknown): ChildRow[] {
  if (!Array.isArray(value)) return [];
  return value.filter(isRecord).map((row) => ({
    name: textOf(row.name),
    date_of_birth: textOf(row.date_of_birth),
    gender: textOf(row.gender),
  }));
}

export function documentRowsOf(value: unknown): DocumentRow[] {
  if (!Array.isArray(value)) return [];
  return value.filter(isRecord).map((row, index) => ({
    serial_number: typeof row.serial_number === 'number' ? row.serial_number : index + 1,
    document_date: textOf(row.document_date) || null,
    document_name: textOf(row.document_name),
    document_type: textOf(row.document_type) || 'original',
  }));
}

/** The value a field starts with in the edit form (text fields as text, yes/no as 'true'/'false'/'', rows as rows). */
export function initialDraft(field: FieldView): unknown {
  if (field.type === 'boolean') return boolTextOf(field.value);
  if (field.key === 'children') return childRowsOf(field.value);
  if (field.key === 'documents') return documentRowsOf(field.value);
  return textOf(field.value);
}

/** The value sent to the server for a draft; null clears the field. */
export function toChange(field: FieldView, draft: unknown): unknown {
  if (field.type === 'boolean') return draft === 'true' ? true : draft === 'false' ? false : null;
  if (field.key === 'children') {
    return childRowsOf(draft).filter((row) => row.name.trim() || row.date_of_birth || row.gender);
  }
  if (field.key === 'documents') return documentRowsOf(draft).filter((row) => row.document_name.trim());
  const text = textOf(draft).trim();
  if (text === '') return null;
  if (field.type === 'number') return Number.isNaN(Number(text)) ? text : Number(text);
  return text;
}

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
