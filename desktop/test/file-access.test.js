'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { createFileAccess } = require('../src/file-access');

function fixture() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'lawyer-fa-'));
  const root = path.join(base, 'Petitions');
  fs.mkdirSync(path.join(root, 'Criminal', 'Ravi'), { recursive: true });
  fs.mkdirSync(path.join(root, 'node_modules'), { recursive: true });
  fs.writeFileSync(path.join(root, 'Criminal', 'Ravi', 'Bail_Petition_Ravi.pdf'), '%PDF-pdf');
  fs.writeFileSync(path.join(root, 'Criminal', 'Ravi', 'notes.txt'), 'hello');
  fs.writeFileSync(path.join(root, 'Divorce_Meenakshi.docx'), 'docx');
  fs.writeFileSync(path.join(root, 'program.exe'), 'bad');
  fs.writeFileSync(path.join(root, 'node_modules', 'hidden.pdf'), 'x');
  fs.writeFileSync(path.join(base, 'secret.txt'), 'outside');
  return { base, root };
}

test('nothing is reachable before a folder is added', () => {
  const { base } = fixture();
  const access = createFileAccess();
  assert.throws(() => access.read(path.join(base, 'secret.txt')), /outside/);
});

test('files inside an added folder can be listed, searched and read; others cannot', () => {
  const { base, root } = fixture();
  const access = createFileAccess();
  access.addRoot(root);
  const top = access.list(root).map((e) => e.name);
  assert.deepStrictEqual(top, ['Criminal', 'Divorce_Meenakshi.docx']);
  const hits = access.search('find the ravi bail petition');
  assert.strictEqual(hits[0].name, 'Bail_Petition_Ravi.pdf');
  assert.ok(!access.search('hidden').length, 'skipped folders are not searched');
  const file = access.read(hits[0].path);
  assert.strictEqual(file.mime, 'application/pdf');
  assert.strictEqual(file.data.toString(), '%PDF-pdf');
  assert.throws(() => access.read(path.join(base, 'secret.txt')), /outside/);
  assert.throws(() => access.read(path.join(root, '..', 'secret.txt')), /outside/);
  assert.throws(() => access.read(path.join(root, 'program.exe')), /not supported/);
});

test('a whole drive cannot be added and the size limit is enforced', () => {
  const { root } = fixture();
  const access = createFileAccess({ maxFileBytes: 2 });
  assert.throws(() => access.addRoot(path.parse(root).root), /not a whole drive/);
  access.addRoot(root);
  assert.throws(() => access.read(path.join(root, 'Divorce_Meenakshi.docx')), /larger than/);
});

test('removing a folder removes access to it', () => {
  const { root } = fixture();
  const access = createFileAccess();
  const real = access.addRoot(root);
  access.removeRoot(real);
  assert.throws(() => access.list(root), /outside/);
});

test('validation: empty files and files whose content does not match the extension are rejected', () => {
  const { root } = fixture();
  const access = createFileAccess();
  access.addRoot(root);
  fs.writeFileSync(path.join(root, 'empty.pdf'), '');
  fs.writeFileSync(path.join(root, 'fake.pdf'), 'MZ this is really an exe');
  fs.writeFileSync(path.join(root, 'fake.docx'), 'not a zip');
  assert.throws(() => access.read(path.join(root, 'empty.pdf')), /empty/);
  assert.throws(() => access.read(path.join(root, 'fake.pdf')), /not a valid PDF/);
  assert.throws(() => access.read(path.join(root, 'fake.docx')), /not a valid/);
  assert.throws(() => access.read(path.join(root, 'missing.pdf')), /not found/);
});
