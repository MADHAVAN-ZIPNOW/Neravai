import type { DashboardModule } from '../registry';
import { AssistantPage } from './pages/assistant-page';

/** Petition drafting assistant. It has its own URL prefix (/assistant) so it never clashes with another module. */
export const assistantModule: DashboardModule = {
  id: 'assistant',
  title: 'Petition Assistant',
  icon: '⚖️',
  homePath: '/assistant',
  pages: [{ path: '/assistant', label: 'Petition Assistant', color: 'violet' }],
  routes: [{ path: '/assistant', element: <AssistantPage /> }],
};
