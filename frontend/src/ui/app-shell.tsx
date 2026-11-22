import type { ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { useRole } from '../hooks/role';
import { useAuth } from '../hooks/use-auth';
import { findModuleForPath } from '../modules/registry';
import { ConnectionIndicator } from './connection-indicator';
import { ErrorBoundary } from './error-boundary';
import { AccountMenu } from './account-menu';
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
        <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-[#e1dfdd] bg-white px-4">
          <ConnectionIndicator />
          <div className="flex min-w-0 items-center gap-3">
            <LanguageSwitch />
            <AccountMenu username={credentials?.username ?? ''} role={role ?? null} onSignOut={logout} />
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
