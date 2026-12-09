'use strict';
/**
 * The file tools the AI uses inside the folder the user chose as the "project" (list, read, write, edit).
 * Every path is resolved against that folder, symlinks included, and refused when it leaves it. Text files only.
 * Before a file is overwritten or edited, a copy of the old version goes to `backupDir` (outside the project).
 * Whether the AI may write is decided by the user in the app (the permission popup); these functions only enforce the folder.
 */
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { searchTree } = require('./search');

const IMAGE_EXT = ['.png', '.jpg', '.jpeg', '.tif', '.tiff'];
const TEXT_EXT = new Set(['.txt', '.md', '.csv', '.json', '.html', '.htm', '.xml']);
const SKIP_DIRS = new Set(['node_modules', '.git', '$recycle.bin', 'system volume information', 'windows', 'program files',
  'program files (x86)', 'programdata', 'appdata']);
const MAX_DOCX_BYTES = 10 * 1024 * 1024;
const MAX_READ_BYTES = 200 * 1024;
const MAX_RETURN_CHARS = 100000;
const MAX_WRITE_CHARS = 500000;
const MAX_LISTED = 200;

class ToolError extends Error {}

function isInside(root, target) {
  const relative = path.relative(root, target);
  return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative));
}

function labelOf(name) {
  const ext = path.extname(name).toLowerCase();
  return TEXT_EXT.has(ext) ? ', text' : ext === '.docx' ? ', Word' : ext === '.pdf' ? ', PDF, read only' : IMAGE_EXT.includes(ext) ? ', picture, read by OCR' : ', not readable here';
}

function sameFile(a, b) {
  const x = path.resolve(a);
  const y = path.resolve(b);
  return process.platform === 'win32' ? x.toLowerCase() === y.toLowerCase() : x === y;
}

function createProjectTools({ backupDir }) {
  let only = null;  // when set, ONE confirmed file is the whole project (a file the user picked after a search of the computer)

  /** The full path of `rel` inside `root`; throws ToolError when it escapes the folder, is hidden, or is not a text file (when asked). */
  function resolve(root, rel, { text = false, docx = false, readable = false, dir = false } = {}) {
    if (typeof rel !== 'string') throw new ToolError('A path is needed.');
    const full = path.resolve(root, rel || '.');
    if (!isInside(root, full)) throw new ToolError('That path is outside the project folder.');
    if (only && !dir && !sameFile(full, only)) throw new ToolError(`Only ${path.basename(only)} can be used. Other files in that folder are not open.`);
    const parts = path.relative(root, full).split(path.sep).filter(Boolean);
    if (parts.some((p) => p.startsWith('.') || SKIP_DIRS.has(p.toLowerCase()))) throw new ToolError('That location is not available.');
    // The deepest part that already exists must really lie inside the folder (a symlink could point out of it).
    let probe = full;
    while (!fs.existsSync(probe) && probe !== root) probe = path.dirname(probe);
    if (!isInside(root, fs.realpathSync.native(probe))) throw new ToolError('That path is outside the project folder.');
    if (readable && !['.docx', '.pdf', ...IMAGE_EXT].includes(path.extname(full).toLowerCase())) throw new ToolError('Only .docx, .pdf and picture files can be used here.');
    if (docx && path.extname(full).toLowerCase() !== '.docx') throw new ToolError('Only .docx Word files can be used here.');
    if (text && !TEXT_EXT.has(path.extname(full).toLowerCase())) {
      throw new ToolError(`Only text files (${[...TEXT_EXT].join(', ')}) can be used here. Ask the user to attach other files with the paperclip.`);
    }
    return full;
  }

  function backup(full) {
    if (!fs.existsSync(full)) return null;
    fs.mkdirSync(backupDir, { recursive: true });
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    const copy = path.join(backupDir, `${stamp}-${path.basename(full)}`);
    fs.copyFileSync(full, copy);
    return copy;
  }

  function listFiles(root, args) {
    if (only) return `${path.basename(only)} (${fs.statSync(only).size} bytes${labelOf(only)})`;
    const dir = resolve(root, args.path || '', { dir: true });
    if (!fs.statSync(dir).isDirectory()) throw new ToolError('That is not a folder.');
    const lines = [];
    for (const dirent of fs.readdirSync(dir, { withFileTypes: true })) {
      if (dirent.name.startsWith('.') || dirent.name.startsWith('~$') || dirent.isSymbolicLink()) continue;  // ~$ = Word's lock file
      if (dirent.isDirectory()) {
        if (!SKIP_DIRS.has(dirent.name.toLowerCase())) lines.push(`${dirent.name}/`);
      } else {
        const stat = fs.statSync(path.join(dir, dirent.name));
        lines.push(`${dirent.name} (${stat.size} bytes${labelOf(dirent.name)})`);
      }
    }
    lines.sort();
    const shown = lines.slice(0, MAX_LISTED);
    return shown.length ? shown.join('\n') + (lines.length > shown.length ? `\n… and ${lines.length - shown.length} more` : '') : '(empty folder)';
  }

  function readFile(root, args) {
    const full = resolve(root, args.path, { text: true });
    const stat = fs.statSync(full);
    if (!stat.isFile()) throw new ToolError('That is not a file.');
    if (stat.size > MAX_READ_BYTES) throw new ToolError(`The file is larger than ${MAX_READ_BYTES / 1024} KB.`);
    const content = fs.readFileSync(full, 'utf8');
    return content.length > MAX_RETURN_CHARS ? `${content.slice(0, MAX_RETURN_CHARS)}\n… (cut)` : content;
  }

  function writeFile(root, args) {
    const full = resolve(root, args.path, { text: true });
    if (typeof args.content !== 'string') throw new ToolError('content is needed.');
    if (args.content.length > MAX_WRITE_CHARS) throw new ToolError('The content is too long.');
    if (fs.existsSync(full) && !fs.statSync(full).isFile()) throw new ToolError('That is not a file.');
    const saved = backup(full);
    fs.mkdirSync(path.dirname(full), { recursive: true });
    if (!isInside(root, fs.realpathSync.native(path.dirname(full)))) throw new ToolError('That path is outside the project folder.');
    fs.writeFileSync(full, args.content, 'utf8');
    return `${saved ? 'Replaced' : 'Created'} ${path.relative(root, full)}.${saved ? ' The old version was backed up.' : ''}`;
  }

  function editFile(root, args) {
    const full = resolve(root, args.path, { text: true });
    if (typeof args.old_string !== 'string' || !args.old_string || typeof args.new_string !== 'string') throw new ToolError('old_string and new_string are needed.');
    if (!fs.existsSync(full) || !fs.statSync(full).isFile()) throw new ToolError('That file was not found.');
    const content = fs.readFileSync(full, 'utf8');
    const crlf = content.includes('\r\n');
    const fit = (s) => (crlf ? s.replace(/\r?\n/g, '\r\n') : s);
    const oldText = fit(args.old_string);
    const count = content.split(oldText).length - 1;
    if (count === 0) throw new ToolError('old_string was not found in the file. Read the file again and copy the text exactly.');
    if (count > 1) throw new ToolError(`old_string appears ${count} times. Include more surrounding text so it matches once.`);
    backup(full);
    fs.writeFileSync(full, content.replace(oldText, () => fit(args.new_string)), 'utf8');
    return `Edited ${path.relative(root, full)}. The old version was backed up.`;
  }

  /** The bytes of a .docx or .pdf, as base64: the server reads the PDF and reads and edits the Word file, this app keeps the folder rules, backup and permission. */
  function readBytes(root, args) {
    const full = resolve(root, args.path, { readable: true });
    const stat = fs.existsSync(full) ? fs.statSync(full) : null;
    if (!stat || !stat.isFile()) throw new ToolError('That file was not found.');
    if (stat.size > MAX_DOCX_BYTES) throw new ToolError('The file is larger than 10 MB.');
    return fs.readFileSync(full).toString('base64');
  }

  function decoded(args) {
    if (typeof args.data !== 'string' || !args.data) throw new ToolError('The file data is missing.');
    const bytes = Buffer.from(args.data, 'base64');
    if (bytes.length > MAX_DOCX_BYTES || bytes.length < 4 || bytes.subarray(0, 2).toString('latin1') !== 'PK') throw new ToolError('That is not a valid .docx.');
    return bytes;
  }

  /** Writes next to the target and renames, so a failure never leaves a half-written Word file. */
  function saveBytes(full, bytes) {
    const temp = `${full}.lawyerai-tmp`;
    try {
      fs.writeFileSync(temp, bytes);
      fs.renameSync(temp, full);
    } catch (error) {
      try { fs.rmSync(temp, { force: true }); } catch { /* nothing to clean */ }
      if (error && (error.code === 'EBUSY' || error.code === 'EPERM' || error.code === 'EACCES')) {
        throw new ToolError('The file could not be saved. Is it open in Word? Close it and try again.');
      }
      throw error;
    }
  }

  function editDocx(root, args) {
    const full = resolve(root, args.path, { docx: true });
    const bytes = decoded(args);
    if (!fs.existsSync(full) || !fs.statSync(full).isFile()) throw new ToolError('That file was not found.');
    const current = crypto.createHash('sha256').update(fs.readFileSync(full)).digest('hex');
    if (current !== args.base_hash) throw new ToolError('The file changed while it was being edited. Read it again and retry.');
    backup(full);
    saveBytes(full, bytes);
    return `Edited ${path.relative(root, full)}. The old version was backed up.`;
  }

  function createDocx(root, args) {
    const full = resolve(root, args.path, { docx: true });
    const bytes = decoded(args);
    if (fs.existsSync(full)) throw new ToolError('That file already exists. Use edit_file to change an existing Word file.');
    fs.mkdirSync(path.dirname(full), { recursive: true });
    if (!isInside(root, fs.realpathSync.native(path.dirname(full)))) throw new ToolError('That path is outside the project folder.');
    saveBytes(full, bytes);
    return `Created ${path.relative(root, full)}.`;
  }

  function searchFiles(root, args) {
    if (only) throw new ToolError('Only one file is open; read it with read_file.');
    const base = resolve(root, args.path || '', { dir: true });
    if (!fs.statSync(base).isDirectory()) throw new ToolError('That is not a folder.');
    try {
      return searchTree({ root, base, query: args.query, textExt: TEXT_EXT, skip: (name) => SKIP_DIRS.has(name.toLowerCase()) });
    } catch (error) {
      throw new ToolError(error instanceof Error ? error.message : 'The search failed.');
    }
  }

  const TOOLS = { search_files: searchFiles, read_bytes: readBytes, edit_docx: editDocx, create_docx: createDocx, list_files: listFiles, read_file: readFile, write_file: writeFile, edit_file: editFile };

  /** Runs one tool in `root`; never throws: {ok, text}. */
  function run(root, tool, args, onlyFile) {
    only = typeof onlyFile === 'string' && onlyFile ? onlyFile : null;
    try {
      const fn = Object.prototype.hasOwnProperty.call(TOOLS, tool) ? TOOLS[tool] : null;
      if (!fn) throw new ToolError('Unknown tool.');
      return { ok: true, text: fn(root, args && typeof args === 'object' ? args : {}) };
    } catch (error) {
      return { ok: false, text: error instanceof ToolError ? error.message : 'The file action failed.' };
    } finally {
      only = null;
    }
  }

  return { run };
}

module.exports = { createProjectTools, TEXT_EXT };
