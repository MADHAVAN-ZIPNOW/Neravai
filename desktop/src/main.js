'use strict';
const { app, BrowserWindow, dialog, ipcMain, session, shell } = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const { createFileAccess } = require('./file-access');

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
  registerIpc();

  // Microphone (voice mode) only for the Lawyer AI page; everything else is refused.
  session.defaultSession.setPermissionRequestHandler((contents, permission, callback, details) => {
    let origin = '';
    try { origin = new URL(details.requestingUrl).origin; } catch { /* leave empty */ }
    callback(permission === 'media' && origin === appOrigin);
  });

  ipcMain.on('desktop:retry', () => { if (win) void win.loadURL(appUrl); });
  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
