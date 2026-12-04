import { templateBuilderApi } from '../services/template-builder-api';
import type { BuildDetail, BuildList, BuildStatus } from '../types';
import { usePolledData } from './use-polled-data';

const ACTIVE: BuildStatus[] = ['queued', 'running'];
export const isActive = (status: BuildStatus): boolean => ACTIVE.includes(status);

/** Up to 100 recent builds, paged on screen; refreshes while any build is queued or running. */
export function useBuilds() {
  return usePolledData<BuildList>(
    () => templateBuilderApi.list(100, 0),
    (list) => list.items.some((item) => isActive(item.status)),
    'builds',
  );
}

export function useBuildDetail(id: string | null) {
  return usePolledData<BuildDetail | null>(
    () => (id === null ? Promise.resolve(null) : templateBuilderApi.get(id)),
    (build) => build !== null && isActive(build.status),
    id,
  );
}
