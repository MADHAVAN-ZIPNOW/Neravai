import { Link, useLocation } from 'react-router-dom';
import { isPageActive, type DashboardModule } from '../modules/registry';
import { BUTTON_COLORS } from './button-colors';

/** The module's pages as a row of big colourful buttons (active filled, others tinted). */
export function PageButtons({ module }: { module: DashboardModule }) {
  const { pathname } = useLocation();
  if (module.pagesInSidebar) return null;
  return (
    <nav aria-label={`${module.title} pages`} className="flex shrink-0 flex-wrap gap-2 px-4 py-3">
      {module.pages.map((page) => {
        const active = isPageActive(page, pathname);
        const colors = BUTTON_COLORS[page.color];
        return (
          <Link
            key={page.path}
            to={page.path}
            aria-current={active ? 'page' : undefined}
            className={`inline-flex min-h-12 items-center rounded-lg px-5 text-base font-semibold transition-colors ${active ? colors.active : colors.tinted}`}
          >
            {page.label}
          </Link>
        );
      })}
    </nav>
  );
}
