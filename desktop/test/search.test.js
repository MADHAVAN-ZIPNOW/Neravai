'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const zlib = require('node:zlib');
const { createProjectTools } = require('../src/project-tools');
const { docxText } = require('../src/search');

/** A real zip with the given entries (deflated, or stored when `store`). */
function makeZip(entries, store = false) {
  const locals = [];
  const central = [];
  let offset = 0;
  for (const [name, content] of Object.entries(entries)) {
    const raw = Buffer.from(content, 'utf8');
    const data = store ? raw : zlib.deflateRawSync(raw);
    const nameBuffer = Buffer.from(name);
    const head = Buffer.alloc(30);
    head.writeUInt32LE(0x04034b50, 0); head.writeUInt16LE(20, 4); head.writeUInt16LE(store ? 0 : 8, 8);
    head.writeUInt32LE(zlib.crc32(raw), 14); head.writeUInt32LE(data.length, 18); head.writeUInt32LE(raw.length, 22); head.writeUInt16LE(nameBuffer.length, 26);
    const entry = Buffer.concat([head, nameBuffer, data]);
    const dir = Buffer.alloc(46);
    dir.writeUInt32LE(0x02014b50, 0); dir.writeUInt16LE(20, 4); dir.writeUInt16LE(20, 6); dir.writeUInt16LE(store ? 0 : 8, 10);
    dir.writeUInt32LE(zlib.crc32(raw), 16); dir.writeUInt32LE(data.length, 20); dir.writeUInt32LE(raw.length, 24); dir.writeUInt16LE(nameBuffer.length, 28);
    dir.writeUInt32LE(offset, 42);
    central.push(Buffer.concat([dir, nameBuffer]));
    locals.push(entry);
    offset += entry.length;
  }
  const centralBuffer = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(central.length, 8); end.writeUInt16LE(central.length, 10);
  end.writeUInt32LE(centralBuffer.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, centralBuffer, end]);
}

const docx = (body, store) => makeZip({ '[Content_Types].xml': '<Types/>', 'word/document.xml': `<w:document><w:body>${body}</w:body></w:document>` }, store);
const para = (text) => `<w:p><w:r><w:t>${text}</w:t></w:r></w:p>`;

function fixture() {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'lawyer-search-'));
  const root = path.join(base, 'Case');
  fs.mkdirSync(path.join(root, 'drafts'), { recursive: true });
  fs.mkdirSync(path.join(root, 'node_modules'), { recursive: true });
  fs.writeFileSync(path.join(root, 'notes.txt'), 'Client met on Monday.\nThe respondent paid advance of Rs 50,000 for the shop.\n');
  fs.writeFileSync(path.join(root, 'drafts', 'plea.docx'), docx(`${para('Petitioner: Ravi')}${para('Rent &amp; advance of Rs 50,000 was paid')}`));
  fs.writeFileSync(path.join(root, 'order.pdf'), Buffer.from('%PDF-1.4'));
  fs.writeFileSync(path.join(root, 'node_modules', 'skip.txt'), 'advance hidden');
  fs.writeFileSync(path.join(base, 'outside.txt'), 'advance outside');
  return { base, root, tools: createProjectTools({ backupDir: path.join(base, 'backups') }) };
}

test('the text of a Word file is read (deflated or stored, entities decoded)', () => {
  assert.strictEqual(docxText(docx(`${para('A &amp; B')}${para('Caf&#233;')}`)).trim(), 'A & B\nCafé');
  assert.strictEqual(docxText(docx(para('plain'), true)).trim(), 'plain');
  assert.strictEqual(docxText(Buffer.from('not a zip at all, just text')), '');
});

test('search finds words inside text and Word files, with where, and skips other places', () => {
  const { root, tools } = fixture();
  const result = tools.run(root, 'search_files', { query: 'advance' });
  assert.ok(result.ok, result.text);
  assert.ok(/^notes\.txt: .*advance of Rs 50,000/m.test(result.text));
  assert.ok(/^drafts\/plea\.docx: .*Rent & advance/m.test(result.text));
  assert.ok(!result.text.includes('skip.txt') && !result.text.includes('outside'));
  assert.ok(result.text.includes('PDF and picture contents are not searched'));
});

test('search by name, by several words anywhere in a file, and for nothing', () => {
  const { root, tools } = fixture();
  assert.ok(tools.run(root, 'search_files', { query: 'order' }).text.includes('order.pdf: (the file name matches)'));
  assert.ok(tools.run(root, 'search_files', { query: 'shop respondent' }).text.includes('notes.txt'));
  assert.ok(tools.run(root, 'search_files', { query: 'zebra' }).text.startsWith('No file mentions that.'));
});

test('search can be limited to a sub-folder, never leaves the project, and needs words', () => {
  const { root, tools } = fixture();
  const sub = tools.run(root, 'search_files', { query: 'advance', path: 'drafts' }).text;
  assert.ok(sub.includes('drafts/plea.docx') && !sub.includes('notes.txt'));
  assert.ok(!tools.run(root, 'search_files', { query: 'advance', path: '..' }).ok);
  assert.ok(!tools.run(root, 'search_files', { query: '   ' }).ok);
});

test('pictures can be read as bytes (for OCR) but not written', () => {
  const { root, tools } = fixture();
  const png = Buffer.from('\x89PNG\r\n\x1a\n', 'latin1');
  fs.writeFileSync(path.join(root, 'scan.png'), png);
  assert.strictEqual(tools.run(root, 'read_bytes', { path: 'scan.png' }).text, png.toString('base64'));
  assert.ok(tools.run(root, 'list_files', {}).text.includes('picture, read by OCR'));
  assert.ok(!tools.run(root, 'write_file', { path: 'scan.png', content: 'x' }).ok);
  assert.ok(!tools.run(root, 'create_docx', { path: 'x.png', data: Buffer.from('PK\x03\x04x').toString('base64') }).ok);
});
