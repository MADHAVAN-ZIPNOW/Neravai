import { apiRequest } from '../../../lib/api-client';
import type { DesktopFile } from '../../../lib/desktop-bridge';

/** Asks the server which of these files (names only, never contents) best match the request. */
export async function rankDesktopFiles(query: string, files: DesktopFile[]): Promise<DesktopFile[]> {
  const result = await apiRequest<{ order: number[]; source: 'model' | 'keywords' }>('/api/desktop/rank-files', {
    method: 'POST',
    body: JSON.stringify({ query, files: files.map((f) => ({ name: f.name, folder: f.folder, modified: f.modified.slice(0, 10) })) }),
  });
  return result.order.map((index) => files[index]).filter((f): f is DesktopFile => Boolean(f));
}
