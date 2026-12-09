'use strict';
/**
 * Finds a file by name anywhere on this computer (the AI's find_on_computer tool), for a user who does not know where it is.
 * The user's own folders (Downloads, Desktop, Documents, OneDrive) are searched first, then every fixed drive. Windows, program and
 * application-data folders, the recycle bin, hidden folders and links are never entered. Only file NAMES are looked at, never contents.
 * It is asynchronous (the app stays responsive) and stops at a time and entry limit.
 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFile } = require('node:child_process');

const WANTED = new Set(['.pdf', '.docx', '.doc', '.txt', '.rtf', '.odt', '.md', '.png', '.jpg', '.jpeg', '.tif', '.tiff']);
const SKIP = new Set(['windows', 'windows.old', 'program files', 'program files (x86)', 'programdata', 'appdata', '$recycle.bin',
  'system volume information', 'recovery', 'perflogs', 'msocache', 'node_modules', 'site-packages', 'intel', 'amd', 'nvidia', 'drivers']);
const STOPWORDS = new Set(['the', 'a', 'an', 'of', 'for', 'to', 'in', 'on', 'my', 'me', 'please', 'find', 'open', 'get', 'show', 'file', 'files',
  'document', 'documents', 'pdf', 'docx', 'doc', 'from', 'and', 'that', 'this', 'with', 'bring', 'fetch', 'search', 'folder', 'named', 'called',
  'is', 'are', 'was', 'it', 'one', 'pc', 'computer', 'laptop', 'system', 'device', 'where']);

function tokens(text) {
  return (String(text || '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).filter((w) => w.length > 1 && !STOPWORDS.has(w));
}

/** 0 when the name does not fit the words; higher is a better fit. All words must be in the name (one may be missing when there are 3 or more). */
function nameScore(name, words, wholeQuery) {
  const base = path.basename(name, path.extname(name)).toLowerCase();
  const hit = words.filter((w) => base.includes(w)).length;
  if (!words.length || !(hit === words.length || (words.length >= 3 && hit >= words.length - 1))) return 0;
  return hit * 10 + (base === wholeQuery.toLowerCase().trim() ? 50 : 0) + (base.replace(/[^\p{L}\p{N}]+/gu, ' ').trim().split(' ').length === words.length ? 5 : 0);
}

function fixedDrives() {
  return new Promise((resolve) => {
    if (process.platform !== 'win32') { resolve(['/']); return; }
    execFile('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
      'Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object { $_.DeviceID }'], { timeout: 6000, windowsHide: true }, (error, stdout) => {
      const found = error ? [] : String(stdout).split(/\s+/).filter((d) => /^[A-Za-z]:$/.test(d)).map((d) => `${d.toUpperCase()}\\`);
      resolve(found.length ? found : [`${(process.env.SystemDrive || 'C:').toUpperCase()}\\`]);
    });
  });
}

function userFolders() {
  const home = os.homedir();
  const names = ['Downloads', 'Desktop', 'Documents'];
  try { for (const d of fs.readdirSync(home)) if (/^onedrive/i.test(d)) names.push(d); } catch { /* no home listing */ }
  return names.map((n) => path.join(home, n)).filter((p) => { try { return fs.statSync(p).isDirectory(); } catch { return false; } });
}

/**
 * @param {{query: string, roots?: string[], limit?: number, maxMs?: number, maxEntries?: number, maxDepth?: number}} options
 *   `roots` replaces the places searched (tests); otherwise the user's folders, then the fixed drives.
 * @returns {Promise<{files: {path:string,name:string,folder:string,size:number,modified:string}[], searched:number, stopped:boolean}>}
 */
async function findFiles({ query, roots, limit = 15, maxMs = 30000, maxEntries = 400000, maxDepth = 9 }) {
  const words = tokens(query);
  if (!words.length) throw new Error('Say the name (or part of the name) of the file.');
  const places = roots || [...userFolders(), ...(await fixedDrives())];
  const started = Date.now();
  const seen = new Set();
  const hits = new Map();
  let searched = 0;
  let stopped = false;

  for (const place of places) {
    const stack = [{ dir: place, depth: 0 }];
    while (stack.length && !stopped) {
      const { dir, depth } = stack.pop();
      const key = dir.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      let dirents;
      try { dirents = await fs.promises.readdir(dir, { withFileTypes: true }); } catch { continue; }
      for (const dirent of dirents) {
        searched += 1;
        if (searched % 2000 === 0) {
          if (Date.now() - started > maxMs || searched > maxEntries) { stopped = true; break; }
          await new Promise((r) => setImmediate(r));  // let the app breathe
        }
        if (dirent.name.startsWith('.') || dirent.name.startsWith('~$') || dirent.isSymbolicLink()) continue;
        const full = path.join(dir, dirent.name);
        if (dirent.isDirectory()) {
          if (depth < maxDepth && !SKIP.has(dirent.name.toLowerCase())) stack.push({ dir: full, depth: depth + 1 });
        } else if (WANTED.has(path.extname(dirent.name).toLowerCase())) {
          const score = nameScore(dirent.name, words, String(query));
          if (score > 0 && !hits.has(full.toLowerCase())) {
            try {
              const stat = await fs.promises.stat(full);
              hits.set(full.toLowerCase(), { path: full, name: dirent.name, folder: dir, size: stat.size, modified: stat.mtime.toISOString(), score });
            } catch { /* vanished meanwhile */ }
          }
        }
      }
    }
    if (stopped || hits.size >= limit * 4) break;
  }
  const files = [...hits.values()].sort((a, b) => b.score - a.score || b.modified.localeCompare(a.modified)).slice(0, limit)
    .map(({ score, ...rest }) => rest);  // eslint-disable-line no-unused-vars
  return { files, searched, stopped };
}

module.exports = { findFiles, tokens, nameScore, WANTED };
