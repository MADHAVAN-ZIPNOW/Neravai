import { Link } from 'react-router-dom';
import { MODULES } from '../modules/registry';

/** Lists modules only (today: Ingestion). Collapses to icons on narrow screens. */
export function Sidebar({ activeId }: { activeId: string }) {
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
              </li>
            );
          })}
        </ul>
      </nav>
    </aside>
  );
}
