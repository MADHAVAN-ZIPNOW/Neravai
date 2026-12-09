'use strict';
/**
 * Safe access to folders on this PC. The user adds a folder; ONLY files inside added folders can be listed, searched or read.
 * Every path is resolved (symlinks too) and checked against the added folders before anything is touched.
 */
const fs = require('node:fs');
const path = require('node:path');

const ALLOWED = new Set(['.pdf', '.docx', '.doc', '.txt', '.rtf', '.odt', '.png', '.jpg', '.jpeg', '.tif', '.tiff']);
const MIME = {
  '.pdf': 'application/pdf',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.doc': 'application/msword',
  '.txt': 'text/plain',
  '.rtf': 'application/rtf',
  '.odt': 'application/vnd.oasis.opendocument.text',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.tif': 'image/tiff',
  '.tiff': 'image/tiff',
};
const SKIP_DIRS = new Set(['node_modules', '.git', '$recycle.bin', 'system volume information', 'windows', 'program files',
  'program files (x86)', 'programdata', 'appdata']);
const STOPWORDS = new Set(['the', 'a', 'an', 'of', 'for', 'to', 'in', 'on', 'my', 'me', 'please', 'find', 'open', 'get', 'show', 'file',
  'files', 'petition', 'document', 'pdf', 'docx', 'from', 'and', 'that', 'this', 'with', 'bring', 'fetch', 'search', 'folder', 'folders', 'device', 'computer', 'laptop', 'system', 'name', 'named', 'called', 'is', 'are', 'was', 'it', 'one', 'pc']);

function isInside(root, target) {
  const relative = path.relative(root, target);
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative));
}

/** Catches files whose content does not match their extension (e.g. a renamed .exe or a corrupt .pdf). */
function signatureMismatch(ext, data) {
  const starts = (...bytes) => bytes.every((b, i) => data[i] === b);
  if (ext === '.pdf' && !starts(0x25, 0x50, 0x44, 0x46)) return 'This file is not a valid PDF.';
  if ((ext === '.docx' || ext === '.odt') && !starts(0x50, 0x4b)) return 'This file is not a valid Word/ODT document.';
  if (ext === '.png' && !starts(0x89, 0x50, 0x4e, 0x47)) return 'This file is not a valid PNG image.';
  if ((ext === '.jpg' || ext === '.jpeg') && !starts(0xff, 0xd8)) return 'This file is not a valid JPEG image.';
  return null;
}

function createFileAccess({ maxFileBytes = 25 * 1024 * 1024, maxDepth = 8, maxScanned = 20000, initialRoots = [] } = {}) {
  let roots = [];

  function canonical(p) {
    return fs.realpathSync.native(p);
  }

  function addRoot(dir) {
    const real = canonical(dir);
    if (!fs.statSync(real).isDirectory()) throw new Error('That is not a folder.');
    if (path.parse(real).root === real) throw new Error('Choose a folder, not a whole drive.');
    if (!roots.includes(real)) roots.push(real);
    return real;
  }

  function removeRoot(dir) {
    roots = roots.filter((r) => r !== dir);
    return roots.slice();
  }

  for (const dir of initialRoots) {
    try { addRoot(dir); } catch { /* a folder that no longer exists is simply dropped */ }
  }

  /** The real path of `p` when it lies inside an added folder; throws otherwise. */
  function allowed(p) {
    if (typeof p !== 'string' || !p) throw new Error('No path given.');
    let real;
    try { real = canonical(p); } catch { throw new Error('That file or folder was not found.'); }
    if (!roots.some((root) => isInside(root, real))) throw new Error('That location is outside the folders you added.');
    return real;
  }

  function describe(full, dirent) {
    let stat;
    try { stat = fs.statSync(full); } catch { return null; }
    return { name: dirent.name, path: full, isDir: dirent.isDirectory(), size: stat.size, modified: stat.mtime.toISOString() };
  }

  function list(dir) {
    const real = allowed(dir);
    const entries = [];
    for (const dirent of fs.readdirSync(real, { withFileTypes: true })) {
      if (dirent.name.startsWith('.') || dirent.isSymbolicLink()) continue;
      const isDir = dirent.isDirectory();
      if (!isDir && !ALLOWED.has(path.extname(dirent.name).toLowerCase())) continue;
      if (isDir && SKIP_DIRS.has(dirent.name.toLowerCase())) continue;
      const item = describe(path.join(real, dirent.name), dirent);
      if (item) entries.push(item);
    }
    entries.sort((a, b) => Number(b.isDir) - Number(a.isDir) || a.name.localeCompare(b.name, undefined, { numeric: true }));
    return entries;
  }

  /** Every allowed file under the added folders (bounded depth and count): {name, path, folder, modified, size}. */
  function walk() {
    const files = [];
    let scanned = 0;
    for (const root of roots) {
      const stack = [{ dir: root, depth: 0 }];
      while (stack.length && scanned < maxScanned) {
        const { dir, depth } = stack.pop();
        let dirents;
        try { dirents = fs.readdirSync(dir, { withFileTypes: true }); } catch { continue; }
        for (const dirent of dirents) {
          if (dirent.name.startsWith('.') || dirent.isSymbolicLink()) continue;
          const full = path.join(dir, dirent.name);
          if (dirent.isDirectory()) {
            if (depth < maxDepth && !SKIP_DIRS.has(dirent.name.toLowerCase())) stack.push({ dir: full, depth: depth + 1 });
          } else if (ALLOWED.has(path.extname(dirent.name).toLowerCase())) {
            scanned += 1;
            let stat;
            try { stat = fs.statSync(full); } catch { continue; }
            files.push({ name: dirent.name, path: full, folder: path.relative(root, dir).split(path.sep).join('/'),
              modified: stat.mtime.toISOString(), size: stat.size });
          }
        }
      }
    }
    return files;
  }

  function keywords(text) {
    return (text.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).filter((w) => w.length > 1 && !STOPWORDS.has(w));
  }

  function score(file, words) {
    const name = file.name.toLowerCase();
    const folder = file.folder.toLowerCase();
    return words.reduce((sum, w) => sum + (name.includes(w) ? 3 : 0) + (folder.includes(w) ? 1 : 0), 0);
  }

  /** Plain keyword search over file and folder names. */
  function search(query, limit = 30) {
    const words = keywords(String(query || ''));
    if (!words.length) return [];
    return walk()
      .map((file) => ({ file, s: score(file, words) }))
      .filter((x) => x.s > 0)
      .sort((a, b) => b.s - a.s || b.file.modified.localeCompare(a.file.modified))
      .slice(0, limit)
      .map((x) => x.file);
  }

  /** The files to show an AI that picks the best match: keyword hits first, then the most recent ones. */
  function candidates(query, limit = 150) {
    const words = keywords(String(query || ''));
    return walk()
      .map((file) => ({ file, s: score(file, words) }))
      .sort((a, b) => b.s - a.s || b.file.modified.localeCompare(a.file.modified))
      .slice(0, limit)
      .map((x) => x.file);
  }

  function read(p) {
    const real = allowed(p);
    const ext = path.extname(real).toLowerCase();
    if (!ALLOWED.has(ext)) throw new Error('This file type is not supported.');
    const stat = fs.statSync(real);
    if (!stat.isFile()) throw new Error('That is not a file.');
    if (stat.size > maxFileBytes) throw new Error(`The file is larger than ${Math.round(maxFileBytes / 1048576)} MB.`);
    if (stat.size === 0) throw new Error('The file is empty.');
    let data;
    try { data = fs.readFileSync(real); } catch (e) {
      throw new Error(e && (e.code === 'EBUSY' || e.code === 'EPERM' || e.code === 'EACCES')
        ? 'The file is open in another program or you do not have permission to read it.' : 'The file could not be read.');
    }
    const bad = signatureMismatch(ext, data);
    if (bad) throw new Error(bad);
    return { name: path.basename(real), mime: MIME[ext] || 'application/octet-stream', data };
  }

  return { addRoot, removeRoot, roots: () => roots.slice(), list, search, candidates, read };
}

module.exports = { createFileAccess, ALLOWED };
