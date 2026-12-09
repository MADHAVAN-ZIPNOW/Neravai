import type { DashboardQuery, UsageDashboardData } from '../types';
import { apiRequest } from '../../../lib/api-client';

export function buildQueryString(query: DashboardQuery): string {
  const params = new URLSearchParams();
  if (query.range === 'custom') {
    if (query.from) params.set('from', query.from);
    if (query.to) params.set('to', query.to);
  } else {
    params.set('range', query.range);
  }
  if (query.feature !== 'all') params.set('feature', query.feature);
  return params.toString();
}

export const fetchUsageDashboard = (query: DashboardQuery) => apiRequest<UsageDashboardData>(`/api/analytics/dashboard?${buildQueryString(query)}`);
