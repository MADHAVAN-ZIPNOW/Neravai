'use strict';
const { app, BrowserWindow, dialog, ipcMain, session, shell } = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const { createFileAccess } = require('./file-access');
const { createProjectTools } = require('./project-tools');
const { findFiles } = require('./find-files');
const { docxText } = require('./search');

/** Where the Lawyer AI web app lives: LAWYER_AI_URL, else userData/config.json, else the packaged app-config.json. */
function resolveAppUrl() {
  if (process.env.LAWYER_AI_URL) return process.env.LAWYER_AI_URL;
  for (const file of [path.join(app.getPath('userData'), 'config.json'), path.join(app.getAppPath(), 'app-config.json')]) {
    try {
      const url = JSON.parse(fs.readFileSync(file, 'utf8')).appUrl;
      if (typeof url === 'string' && url) return url;
    } catch { /* try the next place */ }
  }
  return 'http://localhost:5173';
}

let appUrl;
let appOrigin;
let access;
let projectTools;
const found = new Map();      // files a search of this computer returned (only these can be previewed or confirmed)
const confirmed = new Map();  // files the user said are THE file: the only files outside the added folders the AI may work on
const keyOf = (p) => path.resolve(String(p)).toLowerCase();
let win;
const rootsFile = () => path.join(app.getPath('userData'), 'folders.json');

function loadRoots() {
  try { return JSON.parse(fs.readFileSync(rootsFile(), 'utf8')); } catch { return []; }
}
function saveRoots() {
  fs.writeFileSync(rootsFile(), JSON.stringify(access.roots()));
}

/** Only the Lawyer AI page itself may use the file bridge. */
function trusted(event) {
  try { return new URL(event.senderFrame.url).origin === appOrigin; } catch { return false; }
}
function handle(channel, fn) {
  ipcMain.handle(channel, (event, ...args) => {
    if (!trusted(event)) throw new Error('Not allowed.');
    return fn(event, ...args);
  });
}

function registerIpc() {
  handle('desktop:folders', () => access.roots());
  handle('desktop:pick-folder', async () => {
    const result = await dialog.showOpenDialog(win, { title: 'Choose a folder for Lawyer AI to use', properties: ['openDirectory'] });
    if (result.canceled || !result.filePaths[0]) return null;
    const added = access.addRoot(result.filePaths[0]);
    saveRoots();
    return added;
  });
  handle('desktop:remove-folder', (_e, dir) => { const left = access.removeRoot(String(dir)); saveRoots(); return left; });
  handle('desktop:list', (_e, dir) => access.list(String(dir)));
  handle('desktop:search', (_e, query) => access.search(String(query)));
  handle('desktop:candidates', (_e, query) => access.candidates(String(query)));
  handle('desktop:read', (_e, file) => access.read(String(file)));
  // The AI's file tools: only inside a folder the user added, or on the single file the user confirmed after a search.
  handle('desktop:project-tool', (_e, root, tool, args, onlyFile) => {
    const folder = String(root);
    if (onlyFile) {
      const real = confirmed.get(keyOf(onlyFile));
      if (!real || keyOf(path.dirname(real)) !== keyOf(folder)) return { ok: false, text: 'That file was not confirmed by the user.' };
      return projectTools.run(path.dirname(real), String(tool), args, real);
    }
    if (!access.roots().includes(folder)) return { ok: false, text: 'That folder is not one you added.' };
    return projectTools.run(folder, String(tool), args);
  });

  // Finding a file anywhere on this computer. The page asks the user first; names only, and only what a search returned can be shown.
  handle('desktop:find-files', async (_e, query) => {
    const result = await findFiles({ query: String(query) });
    for (const file of result.files) found.set(keyOf(file.path), file.path);
    return result;
  });
  handle('desktop:found-preview', (_e, file) => {
    const real = found.get(keyOf(file));
    if (!real) throw new Error('That file was not found by the search.');
    const stat = fs.statSync(real);
    if (stat.size > 25 * 1024 * 1024) return { kind: 'none', reason: 'The file is too large to preview.' };
    const ext = path.extname(real).toLowerCase();
    if (ext === '.pdf') return { kind: 'pdf', mime: 'application/pdf', data: fs.readFileSync(real) };
    if (['.png', '.jpg', '.jpeg'].includes(ext)) return { kind: 'image', mime: ext === '.png' ? 'image/png' : 'image/jpeg', data: fs.readFileSync(real) };
    if (['.txt', '.md'].includes(ext)) return { kind: 'text', text: fs.readFileSync(real, 'utf8').slice(0, 20000) };
    if (ext === '.docx') return { kind: 'text', text: docxText(fs.readFileSync(real)).slice(0, 20000) };
    return { kind: 'none', reason: 'No preview for this type. Use Open to look at it.' };
  });
  handle('desktop:confirm-found', (_e, file) => {
    const real = found.get(keyOf(file));
    if (!real) throw new Error('That file was not found by the search.');
    confirmed.set(keyOf(real), real);
    return real;
  });
  handle('desktop:reveal-found', (_e, file) => { const real = found.get(keyOf(file)); if (real) shell.showItemInFolder(real); });
  handle('desktop:open-found', async (_e, file) => { const real = found.get(keyOf(file)); return real ? shell.openPath(real) : 'Not found.'; });
}

function createWindow() {
  win = new BrowserWindow({
    width: 1280, height: 860, minWidth: 900, minHeight: 600, title: 'Lawyer AI', backgroundColor: '#ffffff',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.setMenuBarVisibility(false);
  win.on('page-title-updated', (event) => event.preventDefault());  // keep "Lawyer AI", not the web page's title

  // Links to other sites open in the normal browser; this window never leaves the Lawyer AI address.
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:/i.test(url)) void shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (event, url) => {
    if (url.startsWith('file:')) return;
    if (new URL(url).origin !== appOrigin) { event.preventDefault(); if (/^https?:/i.test(url)) void shell.openExternal(url); }
  });
  win.webContents.on('did-fail-load', (_e, code, _desc, _url, isMainFrame) => {
    if (isMainFrame && code !== -3) void win.loadFile(path.join(__dirname, 'offline.html'), { query: { url: appUrl } });
  });
  void win.loadURL(appUrl);
}

app.whenReady().then(() => {
  appUrl = resolveAppUrl();
  appOrigin = new URL(appUrl).origin;
  access = createFileAccess({ initialRoots: loadRoots() });
  projectTools = createProjectTools({ backupDir: path.join(app.getPath('userData'), 'backups') });
  registerIpc();

  // Microphone (voice mode) only for the Lawyer AI page; everything else is refused.
  session.defaultSession.setPermissionRequestHandler((contents, permission, callback, details) => {
    let origin = '';
    try { origin = new URL(details.requestingUrl).origin; } catch { /* leave empty */ }
    callback(permission === 'media' && origin === appOrigin);
  });

  // ngrok's free plan shows a "Visit Site" warning page to browsers; this header skips it (only for requests to the app itself).
  session.defaultSession.webRequest.onBeforeSendHeaders({ urls: [`${appOrigin}/*`] }, (details, callback) => {
    callback({ requestHeaders: { ...details.requestHeaders, 'ngrok-skip-browser-warning': 'true' } });
  });

  ipcMain.on('desktop:retry', () => { if (win) void win.loadURL(appUrl); });
  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
