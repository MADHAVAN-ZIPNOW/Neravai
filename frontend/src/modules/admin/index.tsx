import type { DashboardModule } from '../registry';
import { ClaudeAccessPage } from './pages/claude-access-page';
import { ClaudeMonitorPage } from './pages/claude-monitor-page';
import { UsersPage } from './pages/users-page';

/** A shield with a key: the Admin area's icon, in the same soft-tint Fluent style as the other modules. */
function AdminIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M10 2.5 16 5v4.5c0 3.6-2.5 6.3-6 7.5-3.5-1.2-6-3.9-6-7.5V5z" fill="#e9e3f5" stroke="#5c2e91" />
      <circle cx="10" cy="8.5" r="1.7" stroke="#5c2e91" fill="#ffffff" />
      <path d="M10 10.2V13M10 11.8h1.4" stroke="#5c2e91" />
    </svg>
  );
}

const UsersGlyph = () => (
  <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="#4f52b2" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <circle cx="6" cy="5" r="2.3" />
    <path d="M1.5 13.5c.4-2.4 2.2-3.8 4.5-3.8s4.1 1.4 4.5 3.8M11 3.2a2.3 2.3 0 0 1 0 4.4M12 9.9c1.4.4 2.3 1.6 2.5 3.6" />
  </svg>
);

/** Explicit colours (not currentColor): the selected sidebar row paints its icon tile white, so a white glyph would vanish. */
const ClaudeGlyph = () => (
  <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="#5c2e91" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d="M8 1.5 9.4 6.6 14.5 8 9.4 9.4 8 14.5 6.6 9.4 1.5 8 6.6 6.6z" />
  </svg>
);

/** Admin-only: which person's Claude the app uses, team logins, the admin's own password. Hidden from everyone else (and refused by the server). */
export const adminModule: DashboardModule = {
  id: 'admin',
  title: 'Admin',
  icon: <AdminIcon />,
  homePath: '/admin/claude',
  pagesInSidebar: true,
  adminOnly: true,
  pages: [
    { path: '/admin/claude', label: 'Claude access', color: 'violet', icon: <ClaudeGlyph />, exact: true },
    { path: '/admin/monitor', label: 'Claude Monitor', color: 'cyan', icon: <ClaudeGlyph /> },
    { path: '/admin/users', label: 'Users', color: 'indigo', icon: <UsersGlyph /> },
  ],
  routes: [
    { path: '/admin/claude', element: <ClaudeAccessPage /> },
    { path: '/admin/monitor', element: <ClaudeMonitorPage /> },
    { path: '/admin/users', element: <UsersPage /> },
  ],
};
