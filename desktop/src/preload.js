'use strict';
const { contextBridge, ipcRenderer } = require('electron');

/** The only door from the web page to this PC. Every call is checked again in the main process. */
contextBridge.exposeInMainWorld('lawyerDesktop', {
  isDesktop: true,
  platform: process.platform,
  folders: () => ipcRenderer.invoke('desktop:folders'),
  pickFolder: () => ipcRenderer.invoke('desktop:pick-folder'),
  removeFolder: (dir) => ipcRenderer.invoke('desktop:remove-folder', dir),
  listFolder: (dir) => ipcRenderer.invoke('desktop:list', dir),
  searchFiles: (query) => ipcRenderer.invoke('desktop:search', query),
  fileCandidates: (query) => ipcRenderer.invoke('desktop:candidates', query),
  readFile: (file) => ipcRenderer.invoke('desktop:read', file),
  projectTool: (root, tool, args, onlyFile) => ipcRenderer.invoke('desktop:project-tool', root, tool, args, onlyFile),
  findFiles: (query) => ipcRenderer.invoke('desktop:find-files', query),
  previewFound: (file) => ipcRenderer.invoke('desktop:found-preview', file),
  confirmFound: (file) => ipcRenderer.invoke('desktop:confirm-found', file),
  revealFound: (file) => ipcRenderer.invoke('desktop:reveal-found', file),
  openFound: (file) => ipcRenderer.invoke('desktop:open-found', file),
});
contextBridge.exposeInMainWorld('lawyerDesktopOffline', { retry: () => ipcRenderer.send('desktop:retry') });
