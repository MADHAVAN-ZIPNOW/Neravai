import { useEffect, useState } from 'react';
import { useAuth } from '../../../hooks/use-auth';
import { Card } from '../../../ui/card';
import { EmptyView, ErrorView, LoadingView } from '../../../ui/view-states';
import { customRangeProblem, FilterBar } from '../components/filter-bar';
import { FeaturesDonut } from '../components/features-donut';
import { InsightsPanel } from '../components/insights-panel';
import { KpiCard } from '../components/kpi-card';
import { ActivityDistribution } from '../components/activity-distribution';
import { AssistantBox } from '../components/assistant-box';
import { FeatureBars } from '../components/feature-bars';
import { PerformanceChart } from '../components/performance-chart';
import { WorldMap } from '../components/world-map';
import { Link } from 'react-router-dom';
import { historyApi } from '../../assistant/services/history-api';
import { NO_QUERY, type ConversationSummary } from '../../assistant/history-types';
import { QuickActions } from '../components/quick-actions';
import { RecentActivity } from '../components/recent-activity';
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
  const [history, setHistory] = useState<ConversationSummary[] | null>(null);
  useEffect(() => {
    historyApi.list(NO_QUERY).then((r) => setHistory(r.items)).catch(() => setHistory([]));
  }, []);
  // Any counted event gives a feature share, so a petition-only or voice-only filter still counts as data.
  const hasData = !!data && data.features.length > 0;

  return (
    <div className="mx-auto flex h-full min-h-0 max-w-[1500px] flex-col gap-3">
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
        <div className={`grid min-h-0 flex-1 gap-3 overflow-y-auto pr-1 xl:grid-cols-[minmax(0,1fr)_290px] ${loading ? 'opacity-60 transition-opacity' : ''}`} aria-busy={loading}>
          <div className="grid min-w-0 content-start gap-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {data.kpis.map((kpi) => <KpiCard key={kpi.key} kpi={kpi} />)}
            </div>
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-[2fr_1fr]">
              <Card title="📊 Usage Trend Overview"><div className="h-60"><TrendBars points={data.timeseries} /></div></Card>
              <Card title="Question Sources"><div className="h-60"><FeaturesDonut features={data.features} /></div></Card>
            </div>
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
              <Card title="Global Activity Map"><div className="h-44"><WorldMap /></div></Card>
              <Card title="Top Features Used"><div className="h-44 overflow-hidden"><FeatureBars features={data.features} /></div></Card>
              <Card title="Performance Overview"><div className="h-44"><PerformanceChart points={data.timeseries} /></div></Card>
            </div>
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-[1.4fr_1fr]">
              <Card title="💡 Insights & Highlights"><InsightsPanel kpis={data.kpis} /></Card>
              <Card title="Activity Distribution"><div className="h-24"><ActivityDistribution items={history ?? []} /></div></Card>
            </div>
          </div>
          <div className="grid min-w-0 content-start gap-3">
            <Card title="Recent Activity" actions={<Link to="/assistant" className="text-xs font-medium text-[#0f6cbd]">View All →</Link>}>
              <RecentActivity items={history} />
            </Card>
            <Card title="Quick Actions"><QuickActions /></Card>
            <AssistantBox />
          </div>
        </div>
      )}
    </div>
  );
}
