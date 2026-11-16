import type { ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { useRole } from '../hooks/role';
import { useAuth } from '../hooks/use-auth';
import { findModuleForPath } from '../modules/registry';
import { ConnectionIndicator } from './connection-indicator';
import { ErrorBoundary } from './error-boundary';
import { LanguageSwitch } from './language-switch';
import { PageButtons } from './page-buttons';
import { Sidebar } from './sidebar';

/**
 * Exactly one viewport tall. Pages are laid out to fit it without scrolling; the main area only scrolls as a
 * safety net, when a page has a minimum height and the window is shorter than that (small laptop screens, zoom).
 */
export function AppShell({ children }: { children: ReactNode }) {
  const { credentials, logout } = useAuth();
  const { role } = useRole();
  const { pathname } = useLocation();
  const module = findModuleForPath(pathname);

  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar activeId={module.id} />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-4">
          <ConnectionIndicator />
          <div className="flex min-w-0 items-center gap-3 text-sm text-slate-700">
            <LanguageSwitch />
            <span className="min-w-0 truncate">
              {credentials?.username}
              {role && <span className="ml-2 rounded bg-slate-200 px-2 py-0.5 text-xs font-medium">{role}</span>}
            </span>
            <button
              type="button"
              onClick={logout}
              className="min-h-11 shrink-0 rounded-md border border-slate-300 px-4 font-medium hover:bg-slate-100"
            >
              Sign out
            </button>
          </div>
        </header>
        <PageButtons module={module} />
        <main className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-4 pb-4">
          <ErrorBoundary key={pathname}>{children}</ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
