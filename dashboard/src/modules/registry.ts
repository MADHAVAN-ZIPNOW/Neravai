import type { ReactElement } from 'react';
import { ingestionModule } from './ingestion';

export interface NavItem {
  path: string;
  label: string;
}

export interface ModuleRoute {
  path: string;
  element: ReactElement;
}

export interface DashboardModule {
  id: string;
  title: string;
  nav: NavItem[];
  routes: ModuleRoute[];
}

/** Add future modules (search, chat, ...) here; the sidebar and router pick them up. */
export const MODULES: DashboardModule[] = [ingestionModule];
