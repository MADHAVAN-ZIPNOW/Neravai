import { useSyncExternalStore } from 'react';

/**
 * The folder the user chose as the working "project" (desktop app only), like Claude desktop's "Project or folder".
 * Kept in this browser profile and shared by every component, so later steps (file tools, permissions) read the same value.
 */
const KEY = 'lawyer-ai-project-folder';
const listeners = new Set<() => void>();

function read(): string | null {
  try { return window.localStorage.getItem(KEY); } catch { return null; }
}

let current: string | null = read();

export function getProjectFolder(): string | null {
  return current;
}

export function setProjectFolder(folder: string | null): void {
  current = folder;
  try {
    if (folder) window.localStorage.setItem(KEY, folder);
    else window.localStorage.removeItem(KEY);
  } catch { /* storage blocked: the choice then lasts until the page is closed */ }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useProjectFolder(): string | null {
  return useSyncExternalStore(subscribe, getProjectFolder, getProjectFolder);
}
