export type RangeKey = '7d' | '30d' | '90d';

export const RANGE_OPTIONS: { key: RangeKey; label: string; days: number }[] = [
  { key: '7d', label: 'Last 7 Days', days: 7 },
  { key: '30d', label: 'Last 30 Days', days: 30 },
  { key: '90d', label: 'Last 90 Days', days: 90 },
];

export type FeatureFilter = 'all' | 'qa' | 'petition' | 'search' | 'voice';

export const FEATURE_OPTIONS: { key: FeatureFilter; label: string }[] = [
  { key: 'all', label: 'All features' },
  { key: 'qa', label: 'Q&A Assistant' },
  { key: 'petition', label: 'Petition Drafting' },
  { key: 'search', label: 'Document Search' },
  { key: 'voice', label: 'Voice Mode' },
];

/** What the filter bar asks for. A custom range carries ISO dates (yyyy-mm-dd). */
export interface DashboardQuery {
  range: RangeKey | 'custom';
  from?: string;
  to?: string;
  feature: FeatureFilter;
}

export const MAX_CUSTOM_DAYS = 366;

export type KpiKey = 'questions' | 'petitions' | 'voice' | 'documents';

export interface Kpi {
  key: KpiKey;
  label: string;
  value: string;
  /** Change versus the previous period, in percent. */
  changePct: number;
  /** One point per bucket, used for the sparkline. */
  series: number[];
}

export interface TimeseriesPoint {
  date: string; // ISO yyyy-mm-dd
  questions: number;
  documents: number;
}

export interface FeatureShare {
  key: string;
  label: string;
  percent: number;
}

export type ActivityType = 'question' | 'petition' | 'voice' | 'document';

export interface RecentActivityItem {
  id: string;
  type: ActivityType;
  text: string;
  at: string; // ISO timestamp
}

export interface UsageDashboardData {
  kpis: Kpi[];
  timeseries: TimeseriesPoint[];
  features: FeatureShare[];
  recent: RecentActivityItem[];
}
