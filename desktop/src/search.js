'use strict';
/**
 * Searching the words inside the files of a folder (the AI's search_files tool).
 * Looks at file names and at the text of text files and Word (.docx) files. PDFs and pictures need OCR, so only their names are searched.
 * A .docx is a zip: its text is read with a small zip reader (no extra package), bounded in size, time and number of files.
 */
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');

const MAX_TEXT_BYTES = 2 * 1024 * 1024;
const MAX_DOCX_BYTES = 20 * 1024 * 1024;
const MAX_XML_BYTES = 50 * 1024 * 1024;
const MAX_FILES = 500;
const MAX_DEPTH = 6;
const MAX_RESULTS = 30;
const MAX_MS = 20000;
const SNIPPET = 70;

/** One file out of a zip (by exact name), or null. Handles stored and deflated entries; refuses anything that would inflate too far. */
function zipEntry(buffer, wanted) {
  let end = buffer.length - 22;
  const floor = Math.max(0, buffer.length - 65557);
  while (end >= floor && buffer.readUInt32LE(end) !== 0x06054b50) end -= 1;
  if (end < floor) return null;
  const count = buffer.readUInt16LE(end + 10);
  let at = buffer.readUInt32LE(end + 16);
  for (let n = 0; n < count; n += 1) {
    if (at + 46 > buffer.length || buffer.readUInt32LE(at) !== 0x02014b50) return null;
    const method = buffer.readUInt16LE(at + 10);
    const packed = buffer.readUInt32LE(at + 20);
    const unpacked = buffer.readUInt32LE(at + 24);
    const nameLength = buffer.readUInt16LE(at + 28);
    const extraLength = buffer.readUInt16LE(at + 30);
    const commentLength = buffer.readUInt16LE(at + 32);
    const local = buffer.readUInt32LE(at + 42);
    if (buffer.toString('utf8', at + 46, at + 46 + nameLength) === wanted) {
      if (unpacked > MAX_XML_BYTES || local + 30 > buffer.length) return null;
      const start = local + 30 + buffer.readUInt16LE(local + 26) + buffer.readUInt16LE(local + 28);
      const data = buffer.subarray(start, start + packed);
      if (method === 0) return data;
      if (method === 8) return zlib.inflateRawSync(data, { maxOutputLength: MAX_XML_BYTES });
      return null;
    }
    at += 46 + nameLength + extraLength + commentLength;
  }
  return null;
}

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };

/** The plain text of a .docx (one line per paragraph), or '' when it cannot be read. */
function docxText(buffer) {
  try {
    const xml = zipEntry(buffer, 'word/document.xml');
    if (!xml) return '';
    return xml.toString('utf8')
      .replace(/<w:tab\s*\/>/g, ' ')
      .replace(/<w:br\s*\/>|<\/w:p>/g, '\n')
      .replace(/<[^>]+>/g, '')
      .replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (match, code) => {
        if (code[0] === '#') {
          const value = code[1].toLowerCase() === 'x' ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10);
          return Number.isFinite(value) && value > 0 && value <= 0x10ffff ? String.fromCodePoint(value) : match;
        }
        return ENTITIES[code.toLowerCase()] || match;
      });
  } catch {
    return '';
  }
}

function snippetAround(text, index, length) {
  const from = Math.max(0, index - SNIPPET);
  const piece = text.slice(from, Math.min(text.length, index + length + SNIPPET)).replace(/\s+/g, ' ').trim();
  return `${from > 0 ? '…' : ''}${piece}${index + length + SNIPPET < text.length ? '…' : ''}`;
}

/** Where `query` appears in `text`: the whole phrase, else (several words) all the words anywhere in the file. null when it does not. */
function findIn(text, phrase, words) {
  const lower = text.toLowerCase();
  const exact = lower.indexOf(phrase);
  if (exact >= 0) return snippetAround(text, exact, phrase.length);
  if (words.length > 1 && words.every((w) => lower.includes(w))) return snippetAround(text, lower.indexOf(words[0]), words[0].length);
  return null;
}

/**
 * Searches under `base` (inside `root`). `skip(name)` says which folder names to leave out. Returns the lines to show the AI.
 * Never follows links, never reads hidden files, and stops early at its limits (and says so).
 */
function searchTree({ root, base, query, textExt, skip }) {
  const phrase = String(query || '').trim().toLowerCase();
  if (!phrase) throw new Error('Say what to search for.');
  if (phrase.length > 200) throw new Error('The search words are too long.');
  const words = phrase.split(/\s+/).filter((w) => w.length > 1);
  const started = Date.now();
  const hits = [];
  let scanned = 0;
  let stopped = false;
  const stack = [{ dir: base, depth: 0 }];
  while (stack.length && !stopped) {
    const { dir, depth } = stack.pop();
    let dirents;
    try { dirents = fs.readdirSync(dir, { withFileTypes: true }); } catch { continue; }
    dirents.sort((a, b) => a.name.localeCompare(b.name));
    for (const dirent of dirents) {
      if (dirent.name.startsWith('.') || dirent.name.startsWith('~$') || dirent.isSymbolicLink()) continue;
      const full = path.join(dir, dirent.name);
      if (dirent.isDirectory()) {
        if (depth < MAX_DEPTH && !skip(dirent.name)) stack.push({ dir: full, depth: depth + 1 });
        continue;
      }
      if (scanned >= MAX_FILES || hits.length >= MAX_RESULTS || Date.now() - started > MAX_MS) { stopped = true; break; }
      scanned += 1;
      const rel = path.relative(root, full).split(path.sep).join('/');
      const ext = path.extname(dirent.name).toLowerCase();
      let found = dirent.name.toLowerCase().includes(phrase) ? '(the file name matches)' : null;
      try {
        const size = fs.statSync(full).size;
        if (!found && textExt.has(ext) && size <= MAX_TEXT_BYTES) found = findIn(fs.readFileSync(full, 'utf8'), phrase, words);
        else if (!found && ext === '.docx' && size <= MAX_DOCX_BYTES) found = findIn(docxText(fs.readFileSync(full)), phrase, words);
      } catch { /* an unreadable file is skipped */ }
      if (found) hits.push(`${rel}: ${found}`);
    }
  }
  const notes = [`Searched ${scanned} files.`, 'PDF and picture contents are not searched; read a PDF or picture with read_file if its name looks relevant.'];
  if (stopped) notes.push('The search stopped early (limit reached): narrow it with path or more specific words.');
  return hits.length ? `${hits.join('\n')}\n\n${notes.join(' ')}` : `No file mentions that.\n\n${notes.join(' ')}`;
}

module.exports = { searchTree, docxText, zipEntry };
