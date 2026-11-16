import { useSyncExternalStore } from 'react';

export type UiLanguage = 'en' | 'ta';

const STORAGE_KEY = 'ui-language';
const listeners = new Set<() => void>();

function load(): UiLanguage {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'ta' ? 'ta' : 'en';
  } catch {
    return 'en';
  }
}

let current: UiLanguage = load();

/** The language screen text is shown in (English or Tamil, never both). */
export function getUiLanguage(): UiLanguage {
  return current;
}

export function setUiLanguage(next: UiLanguage): void {
  current = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    /* private mode: keep the choice for this session only */
  }
  listeners.forEach((listener) => listener());
}

/** Subscribing re-renders the caller when the language changes. */
export function useUiLanguage(): UiLanguage {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    getUiLanguage,
  );
}
