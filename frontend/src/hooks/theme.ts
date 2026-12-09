import { useSyncExternalStore } from 'react';

const KEY = 'theme';
const listeners = new Set<() => void>();
const read = () => (localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light');

/** Puts the saved theme on the page (call once at start). Dark mode is the `dark` class on <html>. */
export function applyTheme(): void {
  document.documentElement.classList.toggle('dark', read() === 'dark');
}

export function toggleTheme(): void {
  localStorage.setItem(KEY, read() === 'dark' ? 'light' : 'dark');
  applyTheme();
  listeners.forEach((l) => l());
}

export function useTheme(): 'light' | 'dark' {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, read);
}
