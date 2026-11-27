'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { createProjectTools } = require('../src/project-tools');

function fixture() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'lawyer-pt-'));
  const root = path.join(base, 'Case');
  fs.mkdirSync(path.join(root, 'drafts'), { recursive: true });
  fs.writeFileSync(path.join(root, 'notes.txt'), 'Petitioner: Ravi\nCourt: Madras High Court\n');
  fs.writeFileSync(path.join(root, 'dos.txt'), 'line one\r\nline two\r\n');
  fs.writeFileSync(path.join(root, 'scan.pdf'), 'pdf');
  fs.writeFileSync(path.join(base, 'secret.txt'), 'outside');
  const backups = path.join(base, 'backups');
  return { base, root, backups, tools: createProjectTools({ backupDir: backups }) };
}

test('list and read stay inside the folder and read text only', () => {
  const { root, tools } = fixture();
  const listed = tools.run(root, 'list_files', {});
  assert.ok(listed.ok && listed.text.includes('notes.txt') && listed.text.includes('drafts/') && listed.text.includes('PDF, read only'));
  assert.strictEqual(tools.run(root, 'read_file', { path: 'notes.txt' }).text, 'Petitioner: Ravi\nCourt: Madras High Court\n');
  assert.ok(!tools.run(root, 'read_file', { path: 'scan.pdf' }).ok);
});

test('paths outside the folder are refused, however they are written', () => {
  const { base, root, tools } = fixture();
  for (const p of ['../secret.txt', path.join(base, 'secret.txt'), 'drafts/../../secret.txt']) {
    const result = tools.run(root, 'read_file', { path: p });
    assert.ok(!result.ok && /outside/.test(result.text), p);
  }
  assert.ok(!tools.run(root, 'write_file', { path: '../new.txt', content: 'x' }).ok);
  assert.ok(!fs.existsSync(path.join(base, 'new.txt')));
});

test('a symlink pointing out of the folder is refused', (t) => {
  const { base, root, tools } = fixture();
  try { fs.symlinkSync(base, path.join(root, 'link'), 'junction'); } catch { t.skip('cannot create a link here'); return; }
  assert.ok(!tools.run(root, 'read_file', { path: 'link/secret.txt' }).ok);
});

test('hidden folders are not available', () => {
  const { root, tools } = fixture();
  fs.mkdirSync(path.join(root, '.git'));
  fs.writeFileSync(path.join(root, '.git', 'config.txt'), 'x');
  assert.ok(!tools.run(root, 'read_file', { path: '.git/config.txt' }).ok);
});

test('edit changes one exact match and backs the old file up', () => {
  const { root, backups, tools } = fixture();
  const result = tools.run(root, 'edit_file', { path: 'notes.txt', old_string: 'Ravi', new_string: 'Kumar' });
  assert.ok(result.ok, result.text);
  assert.strictEqual(fs.readFileSync(path.join(root, 'notes.txt'), 'utf8'), 'Petitioner: Kumar\nCourt: Madras High Court\n');
  const saved = fs.readdirSync(backups);
  assert.strictEqual(saved.length, 1);
  assert.strictEqual(fs.readFileSync(path.join(backups, saved[0]), 'utf8'), 'Petitioner: Ravi\nCourt: Madras High Court\n');
});

test('edit refuses a missing or ambiguous match and leaves the file alone', () => {
  const { root, tools } = fixture();
  fs.writeFileSync(path.join(root, 'twice.txt'), 'a a');
  assert.ok(!tools.run(root, 'edit_file', { path: 'twice.txt', old_string: 'a', new_string: 'b' }).ok);
  assert.ok(!tools.run(root, 'edit_file', { path: 'twice.txt', old_string: 'zzz', new_string: 'b' }).ok);
  assert.strictEqual(fs.readFileSync(path.join(root, 'twice.txt'), 'utf8'), 'a a');
});

test('edit keeps Windows line endings', () => {
  const { root, tools } = fixture();
  assert.ok(tools.run(root, 'edit_file', { path: 'dos.txt', old_string: 'line one\nline two', new_string: 'first\nsecond' }).ok);
  assert.strictEqual(fs.readFileSync(path.join(root, 'dos.txt'), 'utf8'), 'first\r\nsecond\r\n');
});

test('write creates a new file (no backup) and overwrites with a backup; other types are refused', () => {
  const { root, backups, tools } = fixture();
  assert.ok(tools.run(root, 'write_file', { path: 'drafts/new.md', content: '# Draft' }).ok);
  assert.strictEqual(fs.readFileSync(path.join(root, 'drafts', 'new.md'), 'utf8'), '# Draft');
  assert.ok(!fs.existsSync(backups));
  assert.ok(tools.run(root, 'write_file', { path: 'drafts/new.md', content: '# Draft 2' }).ok);
  assert.strictEqual(fs.readdirSync(backups).length, 1);
  assert.ok(!tools.run(root, 'write_file', { path: 'run.exe', content: 'x' }).ok);
  assert.ok(!tools.run(root, 'delete_file', { path: 'notes.txt' }).ok);
});

const crypto = require('node:crypto');
const zipLike = (tag) => Buffer.concat([Buffer.from('PK'), Buffer.from(`\x03\x04 ${tag}`)]);
const b64 = (buffer) => buffer.toString('base64');
const sha = (buffer) => crypto.createHash('sha256').update(buffer).digest('hex');

test('a Word file can be read as bytes, only inside the folder and only .docx', () => {
  const { base, root, tools } = fixture();
  fs.writeFileSync(path.join(root, 'plea.docx'), zipLike('v1'));
  assert.strictEqual(tools.run(root, 'read_bytes', { path: 'plea.docx' }).text, b64(zipLike('v1')));
  assert.ok(!tools.run(root, 'read_bytes', { path: 'notes.txt' }).ok);
  fs.writeFileSync(path.join(base, 'outside.docx'), zipLike('x'));
  assert.ok(!tools.run(root, 'read_bytes', { path: '../outside.docx' }).ok);
  assert.ok(tools.run(root, 'list_files', {}).text.includes('plea.docx (') && tools.run(root, 'list_files', {}).text.includes('Word'));
});

test('editing a Word file saves the new bytes, backs the old ones up, and refuses when the file changed meanwhile', () => {
  const { root, backups, tools } = fixture();
  const file = path.join(root, 'plea.docx');
  fs.writeFileSync(file, zipLike('v1'));
  const stale = tools.run(root, 'edit_docx', { path: 'plea.docx', data: b64(zipLike('v2')), base_hash: sha(zipLike('other')) });
  assert.ok(!stale.ok && /changed/.test(stale.text));
  assert.deepStrictEqual(fs.readFileSync(file), zipLike('v1'));
  const done = tools.run(root, 'edit_docx', { path: 'plea.docx', data: b64(zipLike('v2')), base_hash: sha(zipLike('v1')) });
  assert.ok(done.ok, done.text);
  assert.deepStrictEqual(fs.readFileSync(file), zipLike('v2'));
  assert.deepStrictEqual(fs.readFileSync(path.join(backups, fs.readdirSync(backups)[0])), zipLike('v1'));
  assert.ok(!fs.readdirSync(root).some((n) => n.endsWith('.lawyerai-tmp')));
});

test('a new Word file is created, but an existing one is never replaced, and non-Word data is refused', () => {
  const { root, tools } = fixture();
  assert.ok(tools.run(root, 'create_docx', { path: 'drafts/new.docx', data: b64(zipLike('n')) }).ok);
  assert.ok(!tools.run(root, 'create_docx', { path: 'drafts/new.docx', data: b64(zipLike('m')) }).ok);
  assert.deepStrictEqual(fs.readFileSync(path.join(root, 'drafts', 'new.docx')), zipLike('n'));
  assert.ok(!tools.run(root, 'create_docx', { path: 'x.docx', data: b64(Buffer.from('not a zip')) }).ok);
  assert.ok(!tools.run(root, 'create_docx', { path: '../x.docx', data: b64(zipLike('n')) }).ok);
});

test('a PDF can be read as bytes but never edited or created', () => {
  const { root, tools } = fixture();
  fs.writeFileSync(path.join(root, 'order.pdf'), Buffer.from('%PDF-1.4 test'));
  assert.strictEqual(tools.run(root, 'read_bytes', { path: 'order.pdf' }).text, Buffer.from('%PDF-1.4 test').toString('base64'));
  assert.ok(tools.run(root, 'list_files', {}).text.includes('PDF, read only'));
  assert.ok(!tools.run(root, 'edit_docx', { path: 'order.pdf', data: Buffer.from('PK\x03\x04x').toString('base64'), base_hash: 'x' }).ok);
  assert.ok(!tools.run(root, 'create_docx', { path: 'new.pdf', data: Buffer.from('PK\x03\x04x').toString('base64') }).ok);
  assert.ok(!tools.run(root, 'write_file', { path: 'order.pdf', content: 'x' }).ok);
  assert.ok(!tools.run(root, 'read_bytes', { path: 'notes.txt' }).ok);
});
