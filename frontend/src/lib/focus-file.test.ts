import { describe, expect, it } from 'vitest';
import { fileName, folderOf } from './focus-file';

// Built with join so the backslashes cannot be lost in an escape.
const BACKSLASH = String.fromCharCode(92);
const folder = ['C:', 'Lawyer_AI_Project', 'local-data', 'data', 'processed'].join(BACKSLASH);
const windows = [folder, 'Writ Petition - English - Anbarasan.pdf'].join(BACKSLASH);

describe('paths of files on this PC (Windows and other)', () => {
  it('takes the file name and the folder from a Windows path', () => {
    expect(windows).toContain(BACKSLASH);
    expect(fileName(windows)).toBe('Writ Petition - English - Anbarasan.pdf');
    expect(folderOf(windows)).toBe(folder);
  });

  it('works with forward slashes too', () => {
    expect(fileName('/home/me/docs/plea.docx')).toBe('plea.docx');
    expect(folderOf('/home/me/docs/plea.docx')).toBe('/home/me/docs');
  });

  it('never returns the whole file as its own folder', () => {
    expect(folderOf(windows)).not.toBe(windows);
  });
});
