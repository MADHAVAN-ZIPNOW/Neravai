import { Link, useLocation } from 'react-router-dom';
import { AssistantSessions } from '../modules/assistant/components/assistant-sessions';
import { isPageActive, MODULES } from '../modules/registry';

/** Lists modules only (today: Ingestion). Collapses to icons on narrow screens. */
export function Sidebar({ activeId }: { activeId: string }) {
  const { pathname } = useLocation();
  return (
    <aside className="flex w-16 shrink-0 flex-col gap-2 border-r border-slate-200 bg-white p-2 lg:w-56 lg:p-3">
      <p className="flex h-12 items-center justify-center text-lg font-bold text-slate-900 lg:justify-start lg:px-2">
        <span className="lg:hidden" aria-hidden="true">
          L
        </span>
        <span className="hidden lg:inline">Lawyer AI</span>
      </p>
      <nav aria-label="Modules">
        <ul className="space-y-1">
          {MODULES.map((module) => {
            const active = module.id === activeId;
            return (
              <li key={module.id}>
                <Link
                  to={module.homePath}
                  title={module.title}
                  aria-label={module.title}
                  aria-current={active ? 'page' : undefined}
                  className={`flex min-h-11 items-center justify-center gap-3 rounded-md px-2 text-sm font-semibold lg:justify-start ${active ? 'bg-slate-900 text-white' : 'text-slate-700 hover:bg-slate-200'}`}
                >
                  <span aria-hidden="true" className="text-lg">
                    {module.icon}
                  </span>
                  <span className="hidden lg:inline">{module.title}</span>
                </Link>
                {module.pagesInSidebar && (
                  <ul className="mt-1 hidden space-y-1 lg:block">
                    {module.pages
                      .filter((page) => page.path !== module.homePath)
                      .map((page) => {
                        const pageActive = isPageActive(page, pathname);
                        return (
                          <li key={page.path}>
                            <Link
                              to={page.path}
                              aria-current={pageActive ? 'page' : undefined}
                              className={`flex min-h-11 items-center gap-3 rounded-md px-2 text-sm font-semibold ${pageActive ? 'bg-emerald-100 text-emerald-900' : 'text-slate-700 hover:bg-slate-200'}`}
                            >
                              <span aria-hidden="true" className="text-lg">
                                {page.icon}
                              </span>
                              {page.label}
                            </Link>
                          </li>
                        );
                      })}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="hidden min-h-0 flex-1 flex-col lg:flex">
        <AssistantSessions />
      </div>
    </aside>
  );
}
