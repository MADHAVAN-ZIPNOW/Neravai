import { templateBuilderApi } from '../services/template-builder-api';
import type { BatchLimits } from '../types';
import { usePolledData } from './use-polled-data';

/** The upload limits and accepted formats, read once from the server (never hard-coded in the screen). */
export function useLimits() {
  return usePolledData<BatchLimits>(
    () => templateBuilderApi.limits(),
    () => false,
    'limits',
  );
}
