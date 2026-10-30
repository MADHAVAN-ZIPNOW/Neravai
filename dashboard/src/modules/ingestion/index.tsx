import type { DashboardModule } from '../registry';
import { DatabasePage } from './pages/database-page';
import { DocumentDetailPage } from './pages/document-detail-page';
import { DocumentsPage } from './pages/documents-page';
import { ErrorsPage } from './pages/errors-page';
import { OcrQualityPage } from './pages/ocr-quality-page';
import { OverviewPage } from './pages/overview-page';
import { PipelinePage } from './pages/pipeline-page';
import { QueuePage } from './pages/queue-page';
import { UploadPage } from './pages/upload-page';

export const ingestionModule: DashboardModule = {
  id: 'ingestion',
  title: 'Ingestion',
  nav: [
    { path: '/', label: 'Overview' },
    { path: '/documents', label: 'Documents' },
    { path: '/pipeline', label: 'Pipeline View' },
    { path: '/ocr', label: 'OCR Quality' },
    { path: '/errors', label: 'Errors & Retries' },
    { path: '/database', label: 'Database Health' },
    { path: '/queue', label: 'Queue Health' },
    { path: '/upload', label: 'Upload' },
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
    { path: '/upload', element: <UploadPage /> },
  ],
};
