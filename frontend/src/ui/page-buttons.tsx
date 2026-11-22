import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useElementSize } from '../hooks/use-element-size';
import { isPageActive, type DashboardModule, type ModulePage } from '../modules/registry';
import { ICON_TILE, SELECTED, UNSELECTED } from './button-colors';

const MORE_WIDTH = 96; // room kept for the "More" button when some pages do not fit

function Item({ page, active, onClick }: { page: ModulePage; active: boolean; onClick?: () => void }): ReactNode {
  return (
    <Link
      to={page.path}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={`inline-flex h-9 shrink-0 items-center gap-2 whitespace-nowrap rounded-md px-3 text-sm font-semibold transition-colors ${active ? SELECTED : UNSELECTED}`}
    >
      <span aria-hidden className={`flex h-[18px] w-[18px] items-center justify-center rounded-[4px] text-white ${active ? 'bg-white/25' : ICON_TILE[page.color]}`}>
        {page.icon ?? page.label.charAt(0)}
      </span>
      {page.label}
    </Link>
  );
}

/**
 * The module's pages as a one-line Fluent command bar (never wraps, so the page below never gets pushed down): the pages
 * that fit are shown, the rest are in a "More" menu, and the current page is always among the shown ones.
 */
export function PageButtons({ module }: { module: DashboardModule }) {
  const { pathname } = useLocation();
  const bar = useElementSize<HTMLDivElement>();
  const measure = useRef<HTMLDivElement>(null);
  const [widths, setWidths] = useState<number[]>([]);
  const [open, setOpen] = useState(false);

  useLayoutEffect(() => {
    const items = measure.current ? Array.from(measure.current.children) as HTMLElement[] : [];
    setWidths(items.map((item) => item.offsetWidth + 4));
  }, [module.id, module.pages.length]);

  if (module.pagesInSidebar || module.pages.length < 2) return null; // one page needs no page bar
  const total = widths.reduce((sum, w) => sum + w, 0);
  let fit = module.pages.length;
  if (widths.length && bar.width && total > bar.width) {
    fit = 0;
    for (let used = 0; fit < widths.length && used + widths[fit] <= bar.width - MORE_WIDTH; fit += 1) used += widths[fit];
  }
  const activeIndex = module.pages.findIndex((page) => isPageActive(page, pathname));
  const shown = module.pages.slice(0, fit);
  if (activeIndex >= fit && fit > 0) shown[fit - 1] = module.pages[activeIndex]; // the current page always shows
  const hidden = module.pages.filter((page) => !shown.includes(page));

  return (
    <nav aria-label={`${module.title} pages`} className="relative flex h-[52px] shrink-0 items-center border-b border-[#edebe9] bg-white px-4">
      <div ref={measure} aria-hidden className="pointer-events-none invisible absolute left-0 top-0 flex gap-1">
        {module.pages.map((page) => <Item key={page.path} page={page} active={false} />)}
      </div>
      <div ref={bar.ref} className="flex min-w-0 flex-1 items-center gap-1 overflow-hidden">
        {shown.map((page) => <Item key={page.path} page={page} active={isPageActive(page, pathname)} />)}
        {hidden.length > 0 && (
          <div className="relative shrink-0">
            <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="menu"
              className={`inline-flex h-9 items-center gap-1.5 rounded-md px-3 text-sm font-semibold ${UNSELECTED}`}>
              More <span aria-hidden className="text-xs">▾</span>
            </button>
          </div>
        )}
      </div>
      {open && hidden.length > 0 && (
        <>
          <button type="button" aria-label="Close menu" className="fixed inset-0 z-40 cursor-default" onClick={() => setOpen(false)} />
          <div role="menu" className="absolute right-4 top-[48px] z-50 min-w-56 rounded-lg border border-[#e1dfdd] bg-white p-1 shadow-lg">
            {hidden.map((page) => (
              <div key={page.path} role="menuitem" className="flex"><Item page={page} active={false} onClick={() => setOpen(false)} /></div>
            ))}
          </div>
        </>
      )}
    </nav>
  );
}
