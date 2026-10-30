import { useState, type ReactNode } from 'react';
import { NavLink } from 'react-router-dom';
import { useRole } from '../hooks/role';
import { useAuth } from '../hooks/use-auth';
import { MODULES } from '../modules/registry';
import { ConnectionIndicator } from './connection-indicator';

function navClass({ isActive }: { isActive: boolean }): string {
  const base = 'flex min-h-11 items-center rounded-md px-3 text-sm font-medium';
  return isActive ? `${base} bg-blue-700 text-white` : `${base} text-slate-700 hover:bg-slate-200`;
}

export function AppShell({ children }: { children: ReactNode }) {
  const { credentials, logout } = useAuth();
  const { role } = useRole();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="min-h-screen lg:flex">
      <aside className={`${menuOpen ? 'block' : 'hidden'} border-b border-slate-200 bg-white p-4 lg:block lg:w-64 lg:shrink-0 lg:border-b-0 lg:border-r`}>
        <p className="mb-4 hidden px-3 text-lg font-semibold text-slate-900 lg:block">Lawyer AI</p>
        <nav aria-label="Main navigation" className="space-y-6">
          {MODULES.map((module) => (
            <div key={module.id}>
              <p className="mb-1 px-3 text-xs font-semibold uppercase tracking-wide text-slate-500">{module.title}</p>
              <ul className="space-y-1">
                {module.nav.map((item) => (
                  <li key={item.path}>
                    <NavLink to={item.path} end={item.path === '/'} className={navClass} onClick={() => setMenuOpen(false)}>
                      {item.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-2">
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-expanded={menuOpen}
              aria-label="Toggle navigation menu"
              onClick={() => setMenuOpen((open) => !open)}
              className="min-h-11 min-w-11 rounded-md border border-slate-300 px-3 text-sm font-medium lg:hidden"
            >
              Menu
            </button>
            <span className="font-semibold text-slate-900 lg:hidden">Lawyer AI</span>
            <ConnectionIndicator />
          </div>
          <div className="flex items-center gap-3 text-sm text-slate-700">
            <span>
              {credentials?.username}
              {role && <span className="ml-2 rounded bg-slate-200 px-2 py-0.5 text-xs font-medium">{role}</span>}
            </span>
            <button
              type="button"
              onClick={logout}
              className="min-h-11 rounded-md border border-slate-300 px-4 font-medium hover:bg-slate-100"
            >
              Sign out
            </button>
          </div>
        </header>
        <main className="min-w-0 flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
