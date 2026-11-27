import type { DashboardModule } from '../registry';
import { UsageDashboardPage } from './pages/usage-dashboard-page';

/** Per-user usage summary. Own URL prefix (/usage). Data is mocked until the analytics API (#1953) lands. */
export const usageDashboardModule: DashboardModule = {
  id: 'usage',
  title: 'Dashboard',
  icon: '📊',
  homePath: '/usage',
  pages: [{ path: '/usage', label: 'Usage Dashboard', color: 'indigo', exact: true }],
  routes: [{ path: '/usage', element: <UsageDashboardPage /> }],
};
