import { Link, useLocation } from 'react-router-dom';
import { MsLogo } from './ms-logo';
import { isPageActive, MODULES } from '../modules/registry';

/** Lists modules only (today: Ingestion). Collapses to icons on narrow screens. */
export function Sidebar({ activeId }: { activeId: string }) {
  const { pathname } = useLocation();
  return (
    <aside className="flex w-16 shrink-0 flex-col gap-2 border-r border-[#e1dfdd] bg-[#faf9f8] p-2 lg:w-56 lg:p-3">
      <p className="flex h-12 items-center justify-center gap-2.5 text-lg font-semibold text-[#201f1e] lg:justify-start lg:px-2">
        <MsLogo size={22} />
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
                  className={`relative flex min-h-11 items-center justify-center gap-3 rounded-md px-2 text-sm lg:justify-start ${active ? 'bg-[#eff6fc] font-semibold text-[#201f1e]' : 'text-[#323130] hover:bg-[#f3f2f1]'}`}
                >
                  {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-[#0078d4]" aria-hidden="true" />}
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
                              className={`flex min-h-11 items-center gap-3 rounded-md px-2 text-sm ${pageActive ? 'bg-[#eff6fc] font-semibold text-[#201f1e]' : 'text-[#323130] hover:bg-[#f3f2f1]'}`}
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
    </aside>
  );
}
