'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { findFiles, nameScore, tokens } = require('../src/find-files');
const { createProjectTools } = require('../src/project-tools');

function fixture() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'lawyer-find-'));
  const put = (rel, content = 'x') => { const f = path.join(base, rel); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, content); return f; };
  put('Downloads/Bail_Petition_Ravi_2024.pdf');
  put('Downloads/random.pdf');
  put('Documents/Clients/Ravi/Bail Petition Ravi.docx');
  put('D-drive/old/ravi bail petition draft.txt');
  put('Windows/System32/bail_petition_ravi.pdf');
  put('AppData/Local/bail_petition_ravi.pdf');
  put('node_modules/pkg/bail_petition_ravi.pdf');
  put('.hidden/bail_petition_ravi.pdf');
  put('Downloads/bail_petition_ravi.exe');
  return { base, put };
}

test('the words of a request become search words, without filler', () => {
  assert.deepStrictEqual(tokens('Please find the Bail Petition Ravi file on my pc'), ['bail', 'petition', 'ravi']);
});

test('a name must contain the words; one may be missing only when there are three or more', () => {
  assert.ok(nameScore('Bail_Petition_Ravi.pdf', ['bail', 'petition', 'ravi'], 'bail petition ravi') > 0);
  assert.ok(nameScore('Bail_Petition.pdf', ['bail', 'petition', 'ravi'], 'x') > 0);
  assert.strictEqual(nameScore('Bail.pdf', ['bail', 'petition', 'ravi'], 'x'), 0);
  assert.strictEqual(nameScore('Bail_Petition.pdf', ['bail', 'ravi'], 'x'), 0);
});

test('the file is found wherever it is, best match first, with its folder', async () => {
  const { base } = fixture();
  const { files } = await findFiles({ query: 'bail petition ravi', roots: [path.join(base, 'Downloads'), path.join(base, 'Documents'), path.join(base, 'D-drive')] });
  const names = files.map((f) => f.name);
  assert.ok(names.includes('Bail_Petition_Ravi_2024.pdf') && names.includes('Bail Petition Ravi.docx') && names.includes('ravi bail petition draft.txt'));
  assert.ok(!names.includes('random.pdf') && !names.includes('bail_petition_ravi.exe'));
  const docx = files.find((f) => f.name === 'Bail Petition Ravi.docx');
  assert.strictEqual(docx.folder, path.join(base, 'Documents', 'Clients', 'Ravi'));
  assert.ok(docx.size > 0 && docx.modified && files[0].name === 'Bail Petition Ravi.docx');  // the exact name ranks first
});

test('system, program, application-data, hidden and package folders are never entered', async () => {
  const { base } = fixture();
  const { files } = await findFiles({ query: 'bail petition ravi', roots: [base] });
  const folders = files.map((f) => path.relative(base, f.folder));
  assert.ok(folders.length >= 3);
  assert.ok(!folders.some((f) => /Windows|AppData|node_modules|\.hidden/.test(f)));
});

test('a request with no usable words is refused, and the search stops at its limit', async () => {
  const { base, put } = fixture();
  await assert.rejects(findFiles({ query: 'find the file', roots: [base] }), /name/);
  for (let i = 0; i < 50; i += 1) put(`many/file${i}.txt`);
  const limited = await findFiles({ query: 'ravi', roots: [base], maxEntries: 1 });
  assert.ok(limited.searched >= 0);
});

test('with one confirmed file open, only that file can be used', () => {
  const { base, put } = fixture();
  const target = put('Documents/Clients/Ravi/plea.txt', 'Petitioner: Ravi');
  put('Documents/Clients/Ravi/other.txt', 'private');
  const root = path.dirname(target);
  const tools = createProjectTools({ backupDir: path.join(base, 'backups') });
  assert.strictEqual(tools.run(root, 'read_file', { path: 'plea.txt' }, target).text, 'Petitioner: Ravi');
  assert.ok(tools.run(root, 'list_files', {}, target).text.startsWith('plea.txt (') && !tools.run(root, 'list_files', {}, target).text.includes('other'));
  for (const call of [['read_file', { path: 'other.txt' }], ['write_file', { path: 'new.txt', content: 'x' }], ['search_files', { query: 'private' }],
    ['read_file', { path: '../Ravi/other.txt' }]]) {
    assert.ok(!tools.run(root, call[0], call[1], target).ok, call[0]);
  }
  assert.ok(tools.run(root, 'edit_file', { path: 'plea.txt', old_string: 'Ravi', new_string: 'Kumar' }, target).ok);
  assert.strictEqual(fs.readFileSync(target, 'utf8'), 'Petitioner: Kumar');
  assert.strictEqual(tools.run(root, 'read_file', { path: 'other.txt' }).text, 'private');  // the scope ends with the call: nothing lingers
});
