import { Link, useLocation } from 'react-router-dom';
import { useRole } from '../hooks/role';
import { LadyJustice } from './lady-justice';
import { MsLogo } from './ms-logo';
import { isPageActive, MODULES } from '../modules/registry';

// selected item: the blue of the Microsoft logo (#00a4ef), white text; the colour icon sits on a white tile
const SELECTED = 'bg-[#00a4ef] font-semibold text-white shadow-sm';
const IDLE = 'text-[#323130] hover:bg-[#f3f2f1]';

/** Lists modules only (today: Ingestion). Collapses to icons on narrow screens. */
export function Sidebar({ activeId }: { activeId: string }) {
  const { pathname } = useLocation();
  const { isAdmin } = useRole();
  return (
    <aside className="flex w-16 shrink-0 flex-col gap-2 border-r border-[#e1dfdd] bg-[#faf9f8] p-2 lg:w-56 lg:p-3">
      <p className="flex h-12 items-center justify-center gap-2.5 text-lg font-semibold text-[#201f1e] lg:justify-start lg:px-2">
        <MsLogo size={22} />
        <span className="hidden lg:inline">Lawyer AI</span>
      </p>
      <nav aria-label="Modules">
        <ul className="space-y-1">
          {MODULES.filter((module) => !module.adminOnly || isAdmin).map((module) => {
            // a module whose other pages are listed below it is selected only on its own home page, so one item is lit at a time
            const home = module.pages.find((page) => page.path === module.homePath);
            const active = module.id === activeId && (!module.pagesInSidebar || (home ? isPageActive(home, pathname) : true));
            return (
              <li key={module.id}>
                <Link
                  to={module.homePath}
                  title={module.title}
                  aria-label={module.title}
                  aria-current={active ? 'page' : undefined}
                  className={`relative flex min-h-11 items-center justify-center gap-3 rounded-md px-2 text-sm lg:justify-start ${active ? SELECTED : IDLE}`}
                >
                  <span aria-hidden="true" className={`flex rounded-md p-0.5 ${active ? 'bg-white' : ''}`}>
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
                              className={`flex min-h-11 items-center gap-3 rounded-md px-2 text-sm ${pageActive ? SELECTED : IDLE}`}
                            >
                              <span aria-hidden="true" className={`flex rounded-md p-0.5 ${pageActive ? 'bg-white' : ''}`}>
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
      <div className="mt-auto hidden min-h-0 flex-col overflow-hidden rounded-xl bg-gradient-to-b from-[#eaf4fb] to-[#dcebf7] lg:flex">
        <svg viewBox="10 30 220 350" role="img" aria-label="Lady Justice" className="mx-auto min-h-0 w-full flex-1 px-4 pt-3" style={{ maxHeight: '15rem' }}>
          <LadyJustice />
        </svg>
        <div className="px-3 pb-3">
          <p className="text-base font-semibold leading-tight text-[#201f1e]">Smarter Legal Answers</p>
          <p className="text-xs text-[#605e5c]">Powered by Your Knowledge</p>
        </div>
      </div>
      <p className="hidden items-center gap-2 rounded-lg border border-[#e1dfdd] bg-white px-3 py-2 text-xs text-[#323130] lg:flex">
        <span className="h-2 w-2 rounded-full bg-[#107c10]" />
        <span><span className="block font-semibold">System Online</span>All services running</span>
      </p>
    </aside>
  );
}
