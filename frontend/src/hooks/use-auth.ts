import { useSyncExternalStore } from 'react';
import {
  clearCredentials,
  getCredentials,
  setCredentials,
  subscribeCredentials,
  type Credentials,
} from '../lib/auth-store';

export function useAuth() {
  const credentials = useSyncExternalStore(subscribeCredentials, getCredentials);
  return {
    credentials,
    isAuthenticated: credentials !== null,
    login: (next: Credentials) => setCredentials(next),
    logout: () => clearCredentials(),
  };
}
