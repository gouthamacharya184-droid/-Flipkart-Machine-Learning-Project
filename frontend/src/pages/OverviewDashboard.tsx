import React from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  MessageSquare,
  PackageCheck,
  RefreshCw,
  Smile,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react';
import { api } from '../api/client';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  AlertBanner,
  Button,
  ChartCard,
  EmptyState,
  SectionHeader,
  StartupSyncCard,
  StatCard,
} from '../components/ui/Primitives';

const PALETTE = ['#2563EB', '#60A5FA', '#102A56', '#3B82F6', '#93C5FD', '#1D4ED8'];
const SENTIMENT_COLORS: Record<string, string> = {
  Positive: '#16A34A',
  Neutral: '#60A5FA',
  Negative: '#DC2626',
};

const TOOLTIP_STYLE = {
  backgroundColor: '#FFFFFF',
  border: '1px solid #E5EAF3',
  borderRadius: '10px',
  boxShadow: '0 8px 20px rgba(16, 42, 86, 0.08)',
  fontSize: '12px',
  color: '#14213D',
};

export const OverviewDashboard: React.FC = () => {
  const {
    activeDatasetId,
    activeDetail,
    filters,
    defaultStatus,
    isResolvingActive,
    backendError,
    refreshDefaultDataset,
    recoverActiveDataset,
    isSyncingDefault,
  } = useWorkspace();

  const recoveredIdsRef = React.useRef<Set<string>>(new Set());

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['overview', activeDatasetId, filters],
    queryFn: () => api.getOverview(activeDatasetId!, filters),
    enabled: Boolean(activeDatasetId) && !isResolvingActive,
    staleTime: 60000,
    retry: (failureCount, err) => {
      const status = (err as { status?: number })?.status;
      if (status === 404) return false;
      return failureCount < 1;
    },
  });

  // Automatically recover once if the requested dataset ID returned 404 (stale/deleted UUID)
  React.useEffect(() => {
    if (!error || !activeDatasetId) return;
    const status = (error as { status?: number })?.status;
    const msg = (error as Error)?.message || '';
    const isNotFound = status === 404 || /not found/i.test(msg);
    if (isNotFound && !recoveredIdsRef.current.has(activeDatasetId)) {
      recoveredIdsRef.current.add(activeDatasetId);
      void recoverActiveDataset();
    }
  }, [error, activeDatasetId, recoverActiveDataset]);

  if (!activeDatasetId || isResolvingActive) {
    return (
      <StartupSyncCard
        status={defaultStatus}
        backendError={backendError}
        onRetry={() => recoverActiveDataset()}
      />
    );
  }

  if (isLoading) {
    return (
      <StartupSyncCard
        status={
          defaultStatus?.status === 'initializing'
            ? defaultStatus
            : {
                status: 'initializing',
                stage: 'loading_visualizations',
                stage_index: 6,
                stages: defaultStatus?.stages || [
                  'initializing_analytics',
                  'connecting_drive',
                  'downloading_dataset',
                  'validating_csv',
                  'profiling_columns',
                  'preparing_analytics',
                  'loading_visualizations',
                  'dashboard_ready',
                ],
                message: 'Loading executive KPIs and interactive visualizations...',
                dataset_id: activeDatasetId,
                source_type: 'google_drive',
                file_id: defaultStatus?.file_id || '',
                source_url: defaultStatus?.source_url || '',
                filename: activeDetail?.dataset.original_filename || null,
                row_count: activeDetail?.dataset.row_count || null,
                col_count: activeDetail?.dataset.col_count || null,
                checksum_sha256: null,
                cache_status: 'cached',
                stale: false,
                error: null,
                last_synced_at: null,
              }
        }
        onRetry={() => refreshDefaultDataset()}
      />
    );
  }

  if (error) {
    const status = (error as { status?: number })?.status;
    const msg = (error as Error).message;
    const isNotFound = status === 404 || /not found/i.test(msg);
    return (
      <AlertBanner
        tone="critical"
        title="Failed to Load Overview Analytics"
        action={
          <Button
            size="sm"
            variant="outline"
            onClick={() => (isNotFound ? void recoverActiveDataset() : void refetch())}
          >
            <RefreshCw className="w-3.5 h-3.5" />
            {isNotFound ? 'Re-sync Active Dataset' : 'Retry'}
          </Button>
        }
      >
        {msg}
      </AlertBanner>
    );
  }

  if (!data || data.empty) {
    return (
      <EmptyState
        icon={AlertTriangle}
        title="No Interactions Match Active Filters"
        description="Adjust or reset your synchronized filters above to view KPIs and charts."
      />
    );
  }

  const { kpis, charts } = data;
  const csat = kpis.csat || {};

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Executive Overview Dashboard"
        subtitle={`Live customer experience KPIs and interactive analytics from ${
          activeDetail?.dataset.name || 'default Google Drive dataset'
        }.`}
      />

      {defaultStatus?.stale && (
        <AlertBanner
          tone="warning"
          title="Showing Cached Dataset (Google Drive Sync Warning)"
          action={
            <Button size="sm" variant="outline" onClick={() => refreshDefaultDataset()} disabled={isSyncingDefault}>
              <RefreshCw className={`w-3.5 h-3.5 ${isSyncingDefault ? 'animate-spin' : ''}`} />
              Retry Sync
            </Button>
          }
        >
          Unable to refresh remote Google Drive file ({defaultStatus.error}). Displaying last valid cached dataset.
        </AlertBanner>
      )}

      {/* KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Interactions"
          value={kpis.total_interactions.toLocaleString()}
          icon={MessageSquare}
          description="Filtered interaction records in active dataset"
        />
        <StatCard
          label="Unique Orders"
          value={
            kpis.unique_orders !== null && kpis.unique_orders !== undefined
              ? kpis.unique_orders.toLocaleString()
              : kpis.unique_customers !== null
              ? kpis.unique_customers.toLocaleString()
              : 'Unavailable'
          }
          icon={PackageCheck}
          tone={kpis.unique_orders !== null || kpis.unique_customers !== null ? 'blue' : 'neutral'}
          description={
            kpis.order_source_column
              ? `Distinct values in '${kpis.order_source_column}'`
              : kpis.unique_customer_source
              ? `Distinct values in '${kpis.unique_customer_source}'`
              : 'No order identifier mapped'
          }
        />
        <StatCard
          label="Average CSAT Score"
          value={csat.available && !csat.is_categorical ? csat.avg_csat : csat.top_class || 'Unmapped'}
          icon={Smile}
          tone={csat.available ? 'blue' : 'neutral'}
          description={
            csat.scale_info?.available
              ? `Median ${csat.median_csat} • Observed scale [${csat.scale_info.min}–${csat.scale_info.max}]`
              : 'Map target_csat to compute score'
          }
        />
        <StatCard
          label="Satisfaction Rate"
          value={csat.satisfaction_rate_pct !== undefined ? `${csat.satisfaction_rate_pct}%` : 'Unavailable'}
          icon={CheckCircle2}
          tone={
            csat.satisfaction_rate_pct === undefined
              ? 'neutral'
              : csat.satisfaction_rate_pct >= 75
              ? 'success'
              : 'warning'
          }
          description={
            csat.scale_info?.available
              ? `Defined as ${csat.column} >= ${csat.scale_info.high_threshold} (top tier of [${csat.scale_info.min}–${csat.scale_info.max}])`
              : 'Requires numerical CSAT scale'
          }
        />
        <StatCard
          label="High CSAT Records"
          value={csat.high_satisfaction_count !== undefined ? csat.high_satisfaction_count.toLocaleString() : 'Unavailable'}
          badge={csat.high_satisfaction_pct !== undefined ? `${csat.high_satisfaction_pct}%` : undefined}
          icon={ThumbsUp}
          tone="success"
          description={
            csat.scale_info?.available
              ? `Scores >= ${csat.scale_info.high_threshold} across ${csat.valid_count?.toLocaleString()} rated records`
              : 'Based on observed scale upper tier'
          }
        />
        <StatCard
          label="Low CSAT Records"
          value={csat.low_satisfaction_count !== undefined ? csat.low_satisfaction_count.toLocaleString() : 'Unavailable'}
          badge={csat.low_satisfaction_pct !== undefined ? `${csat.low_satisfaction_pct}%` : undefined}
          icon={ThumbsDown}
          tone="critical"
          description={
            csat.scale_info?.available
              ? `Scores <= ${csat.scale_info.low_threshold} (lower tier requiring intervention)`
              : 'Requires numerical CSAT scale'
          }
        />
        <StatCard
          label="Average Handling Time"
          value={kpis.handling_time?.available ? `${kpis.handling_time.avg}` : 'Unavailable'}
          icon={Clock}
          tone={kpis.handling_time?.available ? 'blue' : 'neutral'}
          description={
            kpis.handling_time?.available
              ? `Median ${kpis.handling_time.median} • Valid n=${kpis.handling_time.valid_count?.toLocaleString()} (${kpis.handling_time.missing_pct}% missing)`
              : 'No handling time data available'
          }
        />
        <StatCard
          label="Missing Values"
          value={kpis.missing_cells.toLocaleString()}
          badge={`${kpis.missing_rows_pct}% rows`}
          tone={kpis.missing_rows_pct > 15 ? 'warning' : 'neutral'}
          description={`${kpis.missing_rows.toLocaleString()} records contain at least one missing field`}
        />
      </div>

      {/* 8 Requested Interactive Overview Visualizations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* 1. CSAT score distribution — Bar chart */}
        <ChartCard
          title="1. CSAT Score Distribution"
          subtitle="Bar chart of interaction volume across observed satisfaction scores"
          exportName="csat_distribution"
        >
          {charts.csat_distribution?.length ? (
            <div className="w-full h-[265px]">
              <ResponsiveContainer width="100%" height={265} minWidth={0}>
                <BarChart data={charts.csat_distribution} margin={{ top: 10, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                  <XAxis dataKey="score" tick={{ fontSize: 12, fill: '#64748B' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    formatter={(val: any, _name: any, item: any) => [
                      `${Number(val).toLocaleString()} (${item?.payload?.pct ?? 0}%)`,
                      'Interactions',
                    ]}
                  />
                  <Bar dataKey="count" name="Interactions" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
              Target CSAT column not available.
            </div>
          )}
        </ChartCard>

        {/* 2. Customer interactions over time — Line chart */}
        <ChartCard
          title="2. Customer Interactions Over Time"
          subtitle={`Chronological trend (${charts.trend_source_column || 'timestamp'})`}
          exportName="interaction_trends"
        >
          {charts.interaction_trends?.length ? (
            <div className="w-full h-[265px]">
              <ResponsiveContainer width="100%" height={265} minWidth={0}>
                <LineChart data={charts.interaction_trends} margin={{ top: 10, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                  <XAxis dataKey="period" tick={{ fontSize: 10, fill: '#64748B' }} minTickGap={18} />
                  <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Line
                    type="monotone"
                    dataKey="interactions"
                    name="Interactions"
                    stroke="#2563EB"
                    strokeWidth={2.5}
                    dot={{ r: 2.5, fill: '#102A56' }}
                    activeDot={{ r: 5 }}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
              No valid timestamp column detected for trend analysis.
            </div>
          )}
        </ChartCard>

        {/* 3. Channel distribution — Donut chart */}
        <ChartCard
          title="3. Channel Distribution"
          subtitle="Share of customer interactions across service channels"
          exportName="channel_donut"
        >
          {charts.interactions_by_channel?.length ? (
            <div className="w-full h-[265px]">
              <ResponsiveContainer width="100%" height={265} minWidth={0}>
                <PieChart>
                  <Pie
                    data={charts.interactions_by_channel}
                    dataKey="count"
                    nameKey="channel"
                    cx="50%"
                    cy="48%"
                    innerRadius={56}
                    outerRadius={88}
                    paddingAngle={3}
                    isAnimationActive={false}
                  >
                    {charts.interactions_by_channel.map((_: any, i: number) => (
                      <Cell key={i} fill={PALETTE[i % PALETTE.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    formatter={(val: any, name: any, item: any) => [
                      `${Number(val).toLocaleString()} (${item?.payload?.pct ?? 0}%) • Avg CSAT: ${
                        item?.payload?.avg_csat ?? 'N/A'
                      }`,
                      name,
                    ]}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
              No service channel column mapped.
            </div>
          )}
        </ChartCard>

        {/* 4. Category-wise satisfaction — Horizontal bar chart */}
        <ChartCard
          title="4. Category-wise Satisfaction"
          subtitle="Horizontal comparison of average CSAT across issue categories"
          exportName="category_satisfaction"
        >
          {charts.satisfaction_by_category?.length ? (
            <div className="w-full h-[275px]">
              <ResponsiveContainer width="100%" height={275} minWidth={0}>
                <BarChart
                  data={charts.satisfaction_by_category}
                  layout="vertical"
                  margin={{ top: 6, right: 20, left: 10, bottom: 6 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis type="category" dataKey="category" width={135} tick={{ fontSize: 11, fill: '#14213D' }} />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    formatter={(val: any, _name: any, item: any) => [
                      `${val} (n=${Number(item?.payload?.count || 0).toLocaleString()})`,
                      charts.satisfaction_by_category[0]?.avg_csat !== null ? 'Avg CSAT' : 'Count',
                    ]}
                  />
                  <Bar
                    dataKey={charts.satisfaction_by_category[0]?.avg_csat !== null ? 'avg_csat' : 'count'}
                    name={charts.satisfaction_by_category[0]?.avg_csat !== null ? 'Avg CSAT' : 'Count'}
                    fill="#60A5FA"
                    radius={[0, 6, 6, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[275px] flex items-center justify-center text-xs text-[#64748B]">
              No issue category column mapped.
            </div>
          )}
        </ChartCard>

        {/* 5. Product category analysis — Bar chart */}
        <ChartCard
          title="5. Product Category Analysis"
          subtitle={
            kpis.product_missing_count > 0
              ? `Valid non-missing categories (${kpis.product_missing_pct}% rows missing product category)`
              : 'Interaction volume across product categories'
          }
          exportName="product_distribution"
        >
          {charts.product_category_distribution?.length ? (
            <div className="w-full h-[265px]">
              <ResponsiveContainer width="100%" height={265} minWidth={0}>
                <BarChart data={charts.product_category_distribution} margin={{ top: 10, right: 14, left: 0, bottom: 28 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                  <XAxis
                    dataKey="product_category"
                    tick={{ fontSize: 10, fill: '#64748B' }}
                    interval={0}
                    angle={-20}
                    textAnchor="end"
                    height={52}
                  />
                  <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    formatter={(val: any, _name: any, item: any) => [
                      `${Number(val).toLocaleString()} • Avg CSAT: ${item?.payload?.avg_csat ?? 'N/A'}`,
                      'Interactions',
                    ]}
                  />
                  <Bar dataKey="count" name="Interactions" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
              Insufficient non-missing product category data.
            </div>
          )}
        </ChartCard>

        {/* 6. Customer remarks sentiment — Donut chart */}
        <ChartCard
          title="6. Customer Remarks Sentiment"
          subtitle="NLP sentiment breakdown on non-empty customer feedback"
          exportName="remarks_sentiment"
        >
          {charts.sentiment_distribution?.length ? (
            <div className="w-full h-[265px]">
              <ResponsiveContainer width="100%" height={265} minWidth={0}>
                <PieChart>
                  <Pie
                    data={charts.sentiment_distribution}
                    dataKey="count"
                    nameKey="sentiment"
                    cx="50%"
                    cy="48%"
                    innerRadius={56}
                    outerRadius={88}
                    paddingAngle={3}
                    isAnimationActive={false}
                  >
                    {charts.sentiment_distribution.map((entry: any) => (
                      <Cell key={entry.sentiment} fill={SENTIMENT_COLORS[entry.sentiment] || '#2563EB'} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    formatter={(val: any, name: any, item: any) => [
                      `${Number(val).toLocaleString()} (${item?.payload?.pct ?? 0}%)`,
                      name,
                    ]}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
              Customer remarks NLP unavailable or insufficient text data.
            </div>
          )}
        </ChartCard>

        {/* 7. Handling-time distribution — Histogram */}
        <ChartCard
          title="7. Handling-Time Distribution"
          subtitle={
            kpis.handling_time?.available
              ? `Histogram across ${kpis.handling_time.valid_count?.toLocaleString()} valid records (${kpis.handling_time.missing_pct}% missing)`
              : 'Histogram of connected handling duration'
          }
          exportName="handling_time_dist"
        >
          {charts.handling_time_distribution?.length ? (
            <div className="w-full h-[265px]">
              <ResponsiveContainer width="100%" height={265} minWidth={0}>
                <BarChart
                  data={charts.handling_time_distribution}
                  barCategoryGap={2}
                  margin={{ top: 10, right: 14, left: 0, bottom: 20 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                  <XAxis
                    dataKey="bin"
                    tick={{ fontSize: 10, fill: '#64748B' }}
                    angle={-25}
                    textAnchor="end"
                    height={46}
                  />
                  <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" name="Interactions" fill="#60A5FA" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
              No handling time values available.
            </div>
          )}
        </ChartCard>

        {/* 8. Agent performance — Ranked horizontal bar chart with sample counts */}
        <ChartCard
          title="8. Agent Performance (Sample-Guarded)"
          subtitle="Top & lowest-scoring agents with interaction count (n)"
          exportName="agent_performance"
        >
          {charts.agent_performance?.length ? (
            <div className="w-full h-[275px]">
              <ResponsiveContainer width="100%" height={275} minWidth={0}>
                <BarChart
                  data={charts.agent_performance}
                  layout="vertical"
                  margin={{ top: 6, right: 20, left: 16, bottom: 6 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis type="category" dataKey="label" width={145} tick={{ fontSize: 10, fill: '#14213D' }} />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    formatter={(val: any, _name: any, item: any) => [
                      `Avg CSAT ${val} (n=${Number(item?.payload?.count || 0).toLocaleString()} interactions)`,
                      item?.payload?.agent || 'Agent',
                    ]}
                  />
                  <Bar dataKey="avg_csat" name="Avg CSAT" fill="#102A56" radius={[0, 6, 6, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-[275px] flex items-center justify-center text-xs text-[#64748B]">
              Agent performance unavailable for active filter slice.
            </div>
          )}
        </ChartCard>
      </div>

      {/* Additional Monthly & Response Latency Panels */}
      {(charts.monthly_trends?.length > 0 || charts.issue_response_performance?.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {charts.monthly_trends?.length > 0 && (
            <ChartCard
              title="Monthly Interaction Volume Trend"
              subtitle={`Area trend from '${charts.monthly_source_column || 'timestamp'}'`}
              exportName="monthly_trends"
            >
              <div className="w-full h-[235px]">
                <ResponsiveContainer width="100%" height={235} minWidth={0}>
                  <AreaChart data={charts.monthly_trends} margin={{ top: 10, right: 16, left: 0, bottom: 6 }}>
                    <defs>
                      <linearGradient id="monthlyAreaGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#2563EB" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#60A5FA" stopOpacity={0.04} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                    <XAxis dataKey="period" tick={{ fontSize: 10, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Area
                      type="monotone"
                      dataKey="interactions"
                      name="Interactions"
                      stroke="#102A56"
                      strokeWidth={2}
                      fill="url(#monthlyAreaGrad)"
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          )}

          {charts.issue_response_performance?.length > 0 && (
            <ChartCard
              title="Issue Response Latency Performance"
              subtitle="Time elapsed between Issue Reported and Issue Responded"
              exportName="response_performance"
            >
              <div className="w-full h-[235px]">
                <ResponsiveContainer width="100%" height={235} minWidth={0}>
                  <BarChart data={charts.issue_response_performance}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                    <XAxis dataKey="bucket" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="count" name="Interactions" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false}>
                      {charts.issue_response_performance.map((_: any, i: number) => (
                        <Cell key={i} fill={PALETTE[i % PALETTE.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          )}
        </div>
      )}
    </div>
  );
};
