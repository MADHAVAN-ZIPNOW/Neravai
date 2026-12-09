import type { ReactElement, ReactNode } from 'react';
import type { ButtonColor } from '../ui/button-colors';
import { adminModule } from './admin';
import { assistantModule } from './assistant';
import { ingestionModule } from './ingestion';
import { templateBuilderModule } from './template-builder';
import { usageDashboardModule } from './usage-dashboard';

/** One big colourful button in the module's top row. */
export interface ModulePage {
  path: string;
  label: string;
  color: ButtonColor;
  /** Emoji shown beside the page in the sidebar (only used when the module lists its pages there). */
  icon?: ReactNode;
  /** Lit only on exactly this path, not on nested ones (a sibling page may live under it). */
  exact?: boolean;
}

export interface ModuleRoute {
  path: string;
  element: ReactElement;
}

export interface DashboardModule {
  id: string;
  title: string;
  /** Short glyph shown in the (collapsed) sidebar. */
  icon: ReactNode;
  homePath: string;
  pages: ModulePage[];
  routes: ModuleRoute[];
  /** List the pages (other than home) under the module link in the sidebar instead of as top buttons. */
  pagesInSidebar?: boolean;
  /** Shown in the sidebar only to the admin login (the server enforces it too). */
  adminOnly?: boolean;
}

/**
 * The sidebar lists these. To add a module (Search, Chat, ...): create modules/<name>/index.tsx exporting a
 * DashboardModule with its own pages and routes (give it its own URL prefix), and add it here.
 */
export const MODULES: DashboardModule[] = [ingestionModule, templateBuilderModule, assistantModule, adminModule, usageDashboardModule];

/** A page button is active for its own path and for nested paths (e.g. /documents/5 keeps Documents lit). */
export function isPageActive(page: ModulePage, pathname: string): boolean {
  if (page.path === '/' || page.exact) return pathname === page.path;
  return pathname === page.path || pathname.startsWith(`${page.path}/`);
}

export function findModuleForPath(pathname: string): DashboardModule {
  return MODULES.find((module) => module.pages.some((page) => isPageActive(page, pathname))) ?? MODULES[0];
}
