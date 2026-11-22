import { TemplateIcon } from '../../ui/fluent-icons';
import { SparkleGlyph } from '../../ui/page-glyphs';
import type { DashboardModule } from '../registry';
import { TemplateBuilderPage } from './pages/template-builder-page';

/** Builds petition templates from uploaded PDF/DOCX files. Own URL prefix (/template-builder). */
export const templateBuilderModule: DashboardModule = {
  id: 'template-builder',
  title: 'Template Builder',
  icon: <TemplateIcon />,
  homePath: '/template-builder',
  pages: [{ path: '/template-builder', label: 'Upload & Builds', color: 'fuchsia', icon: <SparkleGlyph /> }],
  routes: [{ path: '/template-builder', element: <TemplateBuilderPage /> }],
};
