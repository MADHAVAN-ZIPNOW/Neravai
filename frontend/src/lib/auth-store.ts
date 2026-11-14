export interface Credentials {
  username: string;
  password: string;
}

const STORAGE_KEY = 'lawyer-ai-credentials';
const listeners = new Set<() => void>();

function loadStored(): Credentials | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<Credentials>;
    if (typeof parsed.username === 'string' && typeof parsed.password === 'string') {
      return { username: parsed.username, password: parsed.password };
    }
  } catch {
    // sessionStorage can be blocked; fall back to in-memory only.
  }
  return null;
}

let current: Credentials | null = loadStored();

function notify(): void {
  listeners.forEach((listener) => listener());
}

export function getCredentials(): Credentials | null {
  return current;
}

export function setCredentials(credentials: Credentials): void {
  current = credentials;
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(credentials));
  } catch {
    // in-memory copy is still valid
  }
  notify();
}

export function clearCredentials(): void {
  current = null;
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // nothing to clear
  }
  notify();
}

export function subscribeCredentials(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
