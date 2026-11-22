import { IngestIcon } from '../../ui/fluent-icons';
import type { DashboardModule } from '../registry';
import { ArchivePage } from './pages/archive-page';
import { DatabasePage } from './pages/database-page';
import { DocumentDetailPage } from './pages/document-detail-page';
import { DocumentsPage } from './pages/documents-page';
import { ErrorsPage } from './pages/errors-page';
import { ImagesPage } from './pages/images-page';
import { OcrQualityPage } from './pages/ocr-quality-page';
import { OverviewPage } from './pages/overview-page';
import { PipelinePage } from './pages/pipeline-page';
import { QualityPage } from './pages/quality-page';
import { QueuePage } from './pages/queue-page';
import { UploadPage } from './pages/upload-page';

export const ingestionModule: DashboardModule = {
  id: 'ingestion',
  title: 'Ingestion',
  icon: <IngestIcon />,
  homePath: '/',
  pages: [
    { path: '/', label: 'Overview', color: 'blue' },
    { path: '/documents', label: 'Documents', color: 'emerald' },
    { path: '/pipeline', label: 'Pipeline View', color: 'violet' },
    { path: '/ocr', label: 'OCR Quality', color: 'orange' },
    { path: '/errors', label: 'Errors & Retries', color: 'rose' },
    { path: '/database', label: 'Database Health', color: 'cyan' },
    { path: '/queue', label: 'Queue Health', color: 'indigo' },
    { path: '/images', label: 'Images', color: 'cyan' },
    { path: '/quality', label: 'Quality', color: 'emerald' },
    { path: '/archive', label: 'Archive', color: 'indigo' },
    { path: '/upload', label: 'Upload', color: 'fuchsia' },
  ],
  routes: [
    { path: '/', element: <OverviewPage /> },
    { path: '/documents', element: <DocumentsPage /> },
    { path: '/documents/:id', element: <DocumentDetailPage /> },
    { path: '/pipeline', element: <PipelinePage /> },
    { path: '/ocr', element: <OcrQualityPage /> },
    { path: '/errors', element: <ErrorsPage /> },
    { path: '/database', element: <DatabasePage /> },
    { path: '/queue', element: <QueuePage /> },
    { path: '/images', element: <ImagesPage /> },
    { path: '/quality', element: <QualityPage /> },
    { path: '/archive', element: <ArchivePage /> },
    { path: '/upload', element: <UploadPage /> },
  ],
};
