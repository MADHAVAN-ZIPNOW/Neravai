import { RANGE_OPTIONS, type DashboardQuery, type UsageDashboardData } from '../types';
import { apiRequest } from '../../../lib/api-client';

/** Set VITE_USAGE_MOCK=true to see the dashboard with made-up numbers (no backend data needed). */
const USE_MOCK = import.meta.env.VITE_USAGE_MOCK === 'true';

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

export async function fetchUsageDashboard(query: DashboardQuery): Promise<UsageDashboardData> {
  if (!USE_MOCK) return apiRequest<UsageDashboardData>(`/api/analytics/dashboard?${buildQueryString(query)}`);
  await new Promise((resolve) => setTimeout(resolve, 300));
  const days = RANGE_OPTIONS.find((option) => option.key === query.range)?.days ?? 30;
  return buildMock(days);
}

function rng(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}

function buildMock(days: number): UsageDashboardData {
  const rand = rng(days);
  const today = new Date();
  const timeseries = Array.from({ length: days }, (_, index) => {
    const day = new Date(today);
    day.setDate(today.getDate() - (days - 1 - index));
    const trend = 1 + index / days;
    return {
      date: day.toISOString().slice(0, 10),
      questions: Math.round((40 + rand() * 50) * trend),
      documents: Math.round(10 + rand() * 20),
    };
  });
  const sum = (pick: (p: (typeof timeseries)[number]) => number) => timeseries.reduce((total, p) => total + pick(p), 0);
  const spark = (scale: number) => Array.from({ length: 12 }, (_, i) => Math.round((i + 2 + rand() * 4) * scale));
  return {
    kpis: [
      { key: 'questions', label: 'Questions Asked', value: String(sum((p) => p.questions)), changePct: 12, series: spark(3) },
      { key: 'petitions', label: 'Petitions Generated', value: '37', changePct: 8, series: spark(2) },
      { key: 'voice', label: 'Voice Interactions', value: '12 hrs', changePct: 20, series: spark(2) },
      { key: 'documents', label: 'Documents Used', value: String(sum((p) => p.documents)), changePct: 5, series: spark(2) },
    ],
    timeseries,
    features: [
      { key: 'qa', label: 'Q&A Assistant', percent: 58 },
      { key: 'petition', label: 'Petition Drafting', percent: 22 },
      { key: 'search', label: 'Document Search', percent: 12 },
      { key: 'voice', label: 'Voice Mode', percent: 8 },
    ],
    recent: [
      { id: '1', type: 'question', text: 'Asked: "What are the grounds for divorce?"', at: minutesAgo(2) },
      { id: '2', type: 'petition', text: 'Generated: Divorce Petition Template', at: minutesAgo(15) },
      { id: '3', type: 'voice', text: 'Used Voice Assistant', at: minutesAgo(60) },
      { id: '4', type: 'document', text: 'Viewed: HCP Case Documents', at: minutesAgo(120) },
    ],
  };
}

function minutesAgo(minutes: number): string {
  return new Date(Date.now() - minutes * 60_000).toISOString();
}
