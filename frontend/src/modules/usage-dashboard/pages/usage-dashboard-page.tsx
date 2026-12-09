import { useEffect, useState } from 'react';
import { useAuth } from '../../../hooks/use-auth';
import { Card } from '../../../ui/card';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { customRangeProblem, FilterBar } from '../components/filter-bar';
import { FeaturesDonut } from '../components/features-donut';
import { KpiCard } from '../components/kpi-card';
import { FeatureBars } from '../components/feature-bars';
import { PerformanceChart } from '../components/performance-chart';
import { TrendBars } from '../components/trend-bars';
import { useUsageDashboard } from '../hooks/use-usage-dashboard';
import type { DashboardQuery } from '../types';

export function UsageDashboardPage() {
  const { credentials } = useAuth();
  const [query, setQuery] = useState<DashboardQuery>({ range: '30d', feature: 'all' });
  // A half-finished or invalid custom range is not sent; the filter bar explains what is wrong.
  const invalidCustom = query.range === 'custom' && customRangeProblem(query.from, query.to) !== null;
  const [applied, setApplied] = useState(query);
  useEffect(() => {
    if (!invalidCustom) setApplied(query);
  }, [query, invalidCustom]);
  const { data, error, loading, reload } = useUsageDashboard(applied);
  // Any counted event gives a feature share, so a petition-only or voice-only filter still counts as data.
  const hasData = !!data && data.features.length > 0;
  const totals = (data?.kpis ?? []).reduce((sum, kpi) => sum + (Number(kpi.value) || 0), 0);

  return (
    <div className="flex h-full min-h-0 w-full flex-col gap-3">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-[#242424]">
            Welcome back{credentials?.username ? `, ${credentials.username}` : ''}! 👋
          </h1>
          <p className="text-sm text-[#616161]">Here's what's happening with your Lawyer AI platform</p>
        </div>
        <FilterBar value={query} onChange={setQuery} />
      </div>

      {error && <ErrorView message={error} onRetry={reload} />}
      {!error && loading && !data && <LoadingView label="Loading usage…" />}
      {!error && data && !hasData && (
        <EmptyView title="No activity in this period" hint="Try another date range, or ask a question or draft a petition." />
      )}
      {!error && data && hasData && (
        <div className={`grid min-h-0 flex-1 grid-rows-[auto_minmax(0,1.15fr)_minmax(0,1fr)] gap-3 ${loading ? 'opacity-60 transition-opacity' : ''}`} aria-busy={loading}>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            {data.kpis.map((kpi) => <KpiCard key={kpi.key} kpi={kpi} share={totals ? Math.round((Number(kpi.value) / totals) * 100) : 0} />)}
          </div>
          <div className="grid min-h-0 grid-cols-1 gap-3 lg:grid-cols-[2fr_1fr]">
            <Card title="Usage Trend Overview" fill><TrendBars points={data.timeseries} /></Card>
            <Card title="Question Sources" fill><FeaturesDonut features={data.features} /></Card>
          </div>
          <div className="grid min-h-0 grid-cols-1 gap-3 lg:grid-cols-[1fr_2fr]">
            <Card title="Top Features Used" fill><FeatureBars features={data.features} /></Card>
            <Card title="Performance Overview" fill><PerformanceChart points={data.timeseries} /></Card>
          </div>
        </div>
      )}
    </div>
  );
}
