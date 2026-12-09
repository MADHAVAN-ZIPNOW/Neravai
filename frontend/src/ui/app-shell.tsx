import type { ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { useRole } from '../hooks/role';
import { useAuth } from '../hooks/use-auth';
import { findModuleForPath } from '../modules/registry';
import { ConnectionIndicator } from './connection-indicator';
import { ErrorBoundary } from './error-boundary';
import { AccountMenu } from './account-menu';
import { LanguageSwitch } from './language-switch';
import { NotificationBell } from './notification-bell';
import { PageButtons } from './page-buttons';
import { Sidebar } from './sidebar';
import { ThemeToggle } from './theme-toggle';

/**
 * Exactly one viewport tall, and nothing scrolls: pages fit the window and page their content (Prev/Next). The page bar is
 * one line (extra pages go into "More"), so it never pushes the page down.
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
            <ThemeToggle />
            <NotificationBell />
            <AccountMenu username={credentials?.username ?? ''} role={role ?? null} onSignOut={logout} />
          </div>
        </header>
        <PageButtons module={module} />
        <main className="min-h-0 flex-1 overflow-hidden bg-[#faf9f8] px-5 pb-4 pt-3">
          <ErrorBoundary key={pathname}>{children}</ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
