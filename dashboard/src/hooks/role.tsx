import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { apiRequest } from '../lib/api-client';

interface RoleValue {
  username: string | null;
  role: string | null;
  /** Write actions (retry, reprocess, delete, upload, review) are admin-only. False until /api/me answers. */
  isAdmin: boolean;
}

const RoleContext = createContext<RoleValue>({ username: null, role: null, isAdmin: false });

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

  const value = useMemo<RoleValue>(
    () => ({ username: identity?.username ?? null, role: identity?.role ?? null, isAdmin: identity?.role === 'admin' }),
    [identity],
  );
  return <RoleContext.Provider value={value}>{children}</RoleContext.Provider>;
}

export function useRole(): RoleValue {
  return useContext(RoleContext);
}
