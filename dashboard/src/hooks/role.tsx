import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { apiRequest } from '../lib/api-client';

export type Role = 'admin' | 'uploader' | 'viewer';

interface RoleValue {
  username: string | null;
  /** null until /api/me answers (or if it fails). */
  role: string | null;
  /** retry, reprocess, delete and page-review actions: admin only. False until /api/me answers. */
  isAdmin: boolean;
  /** Upload page form: admin and uploader. */
  canUpload: boolean;
}

const RoleContext = createContext<RoleValue>({ username: null, role: null, isAdmin: false, canUpload: false });

export function RoleProvider({ children }: { children: ReactNode }) {
  const [identity, setIdentity] = useState<{ username: string; role: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiRequest<{ username: string; role: string }>('/api/me')
      .then((me) => {
        if (!cancelled) setIdentity(me);
      })
      .catch(() => {
        if (!cancelled) setIdentity(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const value = useMemo<RoleValue>(() => {
    const role = identity?.role ?? null;
    return {
      username: identity?.username ?? null,
      role,
      isAdmin: role === 'admin',
      canUpload: role === 'admin' || role === 'uploader',
    };
  }, [identity]);
  return <RoleContext.Provider value={value}>{children}</RoleContext.Provider>;
}

export function useRole(): RoleValue {
  return useContext(RoleContext);
}
