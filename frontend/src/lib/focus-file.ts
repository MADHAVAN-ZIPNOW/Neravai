import { useSyncExternalStore } from 'react';

/**
 * The one file the user confirmed after the AI searched this computer for it (desktop app only). While it is set, the chat works on that
 * file alone. Kept in memory only: the desktop app forgets confirmations when it restarts, so this does too.
 */
let current: string | null = null;
const listeners = new Set<() => void>();

export const getFocusFile = (): string | null => current;

export function setFocusFile(file: string | null): void {
  current = file;
  listeners.forEach((listener) => listener());
}

const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };

export const useFocusFile = (): string | null => useSyncExternalStore(subscribe, getFocusFile, getFocusFile);

export const fileName = (path: string): string => path.split(/[\\/]/).filter(Boolean).pop() ?? path;
export const folderOf = (path: string): string => path.replace(/[\\/][^\\/]*$/, '');
