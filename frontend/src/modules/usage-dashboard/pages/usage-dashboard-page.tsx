import { useEffect, useState } from 'react';
import { useAuth } from '../../../hooks/use-auth';
import { Card } from '../../../ui/card';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { customRangeProblem, FilterBar } from '../components/filter-bar';
import { FeaturesDonut } from '../components/features-donut';
import { InsightsPanel } from '../components/insights-panel';
import { KpiCard } from '../components/kpi-card';
import { RecentActivity } from '../components/recent-activity';
import { UsageChart } from '../components/usage-chart';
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

  return (
    // The app shell never scrolls, so this page scrolls inside itself when the window is short.
    <div className="h-full overflow-y-auto pb-2">
    <div className="mx-auto max-w-6xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-[#242424]">
            Welcome back{credentials?.username ? `, ${credentials.username}` : ''}! 👋
          </h1>
          <p className="text-sm text-[#616161]">Here's your Lawyer AI usage summary</p>
        </div>
        <FilterBar value={query} onChange={setQuery} />
      </div>

      {error && <ErrorView message={error} onRetry={reload} />}
      {!error && loading && !data && <LoadingView label="Loading usage…" />}
      {!error && data && !hasData && (
        <EmptyView title="No activity in this period" hint="Try another date range or feature, or ask a question or draft a petition." />
      )}
      {!error && data && hasData && (
        <div className={loading ? 'space-y-4 opacity-60 transition-opacity' : 'space-y-4'} aria-busy={loading}>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {data.kpis.map((kpi) => (
              <KpiCard key={kpi.key} kpi={kpi} />
            ))}
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Card title="📊 Usage Overview" className="lg:col-span-2">
              <UsageChart points={data.timeseries} />
            </Card>
            <Card title="🎯 Top Features Used">
              <FeaturesDonut features={data.features} />
            </Card>
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="💡 Your Activity Insights">
              <InsightsPanel kpis={data.kpis} />
            </Card>
            <Card title="🕒 Recent Activity">
              <RecentActivity items={data.recent} />
            </Card>
          </div>
        </div>
      )}
    </div>
    </div>
  );
}
