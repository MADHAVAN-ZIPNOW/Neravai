import type { DashboardModule } from '../registry';
import { AssistantPage } from './pages/assistant-page';
import { GeneratedPetitionsPage } from './pages/generated-petitions-page';

/** Petition drafting assistant. It has its own URL prefix (/assistant) so it never clashes with another module. */
export const assistantModule: DashboardModule = {
  id: 'assistant',
  title: 'Lawyer AI Chat',
  icon: '💬',
  homePath: '/assistant',
  pagesInSidebar: true,
  pages: [
    { path: '/assistant', label: 'Lawyer AI Chat', color: 'blue', exact: true },
    { path: '/assistant/petitions', label: 'Generated Petitions', color: 'emerald', icon: '📑' },
  ],
  routes: [
    { path: '/assistant', element: <AssistantPage /> },
    { path: '/assistant/petitions', element: <GeneratedPetitionsPage /> },
  ],
};
