import { UsageIcon } from '../../ui/fluent-icons';
import type { DashboardModule } from '../registry';
import { UsageDashboardPage } from './pages/usage-dashboard-page';

/** Per-user usage summary. Own URL prefix (/usage). Data is mocked until the analytics API (#1953) lands. */
export const usageDashboardModule: DashboardModule = {
  id: 'usage',
  title: 'Usage Dashboard',
  icon: <UsageIcon />,
  homePath: '/usage',
  pages: [{ path: '/usage', label: 'Usage Dashboard', color: 'blue', exact: true }],
  routes: [{ path: '/usage', element: <UsageDashboardPage /> }],
};
