import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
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
import { Activity, Database, ShieldAlert } from 'lucide-react';
import { api } from '../api/client';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  ChartCard,
  EmptyState,
  SectionHeader,
  StartupSyncCard,
} from '../components/ui/Primitives';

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

export const CustomerSatisfactionIntelligence: React.FC = () => {
  const { activeDatasetId, filters, minAgentSamples, setMinAgentSamples, defaultStatus, refreshDefaultDataset } =
    useWorkspace();
  const [activeTab, setActiveTab] = useState<'all' | 'channels' | 'categories' | 'agents' | 'products' | 'nlp'>('all');

  const { data, isLoading } = useQuery({
    queryKey: ['csat-intelligence', activeDatasetId, filters, minAgentSamples],
    queryFn: () => api.getSatisfactionAnalytics(activeDatasetId!, filters, minAgentSamples),
    enabled: Boolean(activeDatasetId),
  });

  if (!activeDatasetId) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={Database}
        title="No Dataset Available for CSAT Intelligence"
        description="Wait for the default Google Drive dataset to finish syncing or upload a CSV in Dataset Management."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  if (isLoading) {
    return <div className="py-12 text-center text-sm text-[#64748B]">Running Customer Satisfaction Intelligence...</div>;
  }

  if (!data || data.empty) {
    return (
      <EmptyState
        icon={Activity}
        title="No Interactions Match Active Filters"
        description="Adjust or reset filters to populate Customer Satisfaction Intelligence."
      />
    );
  }

  const renderDimTable = (title: string, rows: any[], colLabel: string) => (
    <Card className="p-5 overflow-x-auto">
      <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">{title}</h3>
      {!rows.length ? (
        <p className="text-xs text-[#64748B]">Column not mapped or no non-missing values in active dataset.</p>
      ) : (
        <table className="w-full text-xs text-left">
          <thead>
            <tr className="border-b border-[#E5EAF3] text-[#64748B]">
              <th className="py-2 pr-3">{colLabel}</th>
              <th className="py-2 px-2">Interactions (n)</th>
              <th className="py-2 px-2">Volume Share</th>
              <th className="py-2 px-2">Avg CSAT</th>
              <th className="py-2 px-2">95% CI</th>
              <th className="py-2 px-2">High CSAT %</th>
              <th className="py-2 px-2">Low CSAT %</th>
              <th className="py-2 pl-2">Avg Handling Time</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E5EAF3] tabular-nums">
            {rows.map((r: any) => (
              <tr key={r.name} className="hover:bg-slate-50">
                <td className="py-2 pr-3 font-semibold text-[#102A56]">{r.name}</td>
                <td className="py-2 px-2">{r.interaction_count.toLocaleString()}</td>
                <td className="py-2 px-2">{r.volume_share_pct}%</td>
                <td className="py-2 px-2 font-semibold text-[#2563EB]">{r.avg_csat ?? '—'}</td>
                <td className="py-2 px-2 text-[#64748B]">{r.ci95_margin !== undefined ? `±${r.ci95_margin}` : '—'}</td>
                <td className="py-2 px-2 text-[#16A34A]">{r.high_csat_pct !== undefined ? `${r.high_csat_pct}%` : '—'}</td>
                <td className="py-2 px-2 text-[#DC2626]">{r.low_csat_pct !== undefined ? `${r.low_csat_pct}%` : '—'}</td>
                <td className="py-2 pl-2">{r.avg_handling_time ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );

  // Prepare top & bottom reliable agents for comparison chart
  const reliableAgents = data.agents?.reliable || [];
  const sortedByCsat = [...reliableAgents].filter((a: any) => a.avg_csat !== undefined).sort((a: any, b: any) => b.avg_csat - a.avg_csat);
  const agentComparisonSample =
    sortedByCsat.length <= 12
      ? sortedByCsat
      : [...sortedByCsat.slice(0, 6), ...sortedByCsat.slice(-6)].map((a: any) => ({
          ...a,
          label: `${a.name} (n=${a.interaction_count})`,
        }));
  const agentChartData = (sortedByCsat.length <= 12 ? sortedByCsat : agentComparisonSample).map((a: any) => ({
    ...a,
    label: `${a.name} (n=${a.interaction_count})`,
  }));

  const csatTooltip = (val: any, _name: any, item: any) => [
    `${val} (n=${Number(item?.payload?.interaction_count || 0).toLocaleString()})`,
    'Avg CSAT',
  ];

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Customer Satisfaction Intelligence"
        subtitle="Multi-dimensional analytics across service channels, issue categories, sample-guarded agents, shifts, tenure, products, handling time, and NLP sentiment."
      />

      <div className="flex flex-wrap gap-2 border-b border-[#E5EAF3] pb-3">
        {[
          { id: 'all', label: 'All Intelligence Charts (8 Views)' },
          { id: 'channels', label: 'Service Channels' },
          { id: 'categories', label: 'Issue Categories' },
          { id: 'agents', label: 'Agent, Shift & Tenure' },
          { id: 'products', label: 'Product & Price' },
          { id: 'nlp', label: 'Customer Feedback NLP' },
        ].map((t) => (
          <Button
            key={t.id}
            size="sm"
            variant={activeTab === t.id ? 'primary' : 'outline'}
            onClick={() => setActiveTab(t.id as any)}
          >
            {t.label}
          </Button>
        ))}
      </div>

      {/* ALL INTELLIGENCE CHARTS VIEW */}
      {activeTab === 'all' && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* 1. CSAT by service channel */}
            <ChartCard
              title="1. CSAT by Service Channel"
              subtitle="Average CSAT and interaction counts across channels"
              exportName="intel_csat_channel"
            >
              {data.channels?.length ? (
                <div className="w-full h-[260px]">
                  <ResponsiveContainer width="100%" height={260} minWidth={0}>
                    <ComposedChart data={data.channels}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis yAxisId="left" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11, fill: '#102A56' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar yAxisId="right" dataKey="interaction_count" name="Interactions (n)" fill="#93C5FD" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      <Line yAxisId="left" type="monotone" dataKey="avg_csat" name="Avg CSAT" stroke="#102A56" strokeWidth={2.5} isAnimationActive={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[260px] flex items-center justify-center text-xs text-[#64748B]">Channel column not mapped.</div>
              )}
            </ChartCard>

            {/* 2. CSAT by issue category */}
            <ChartCard
              title="2. CSAT by Issue Category"
              subtitle="Horizontal comparison showing avg CSAT & ticket count"
              exportName="intel_csat_category"
            >
              {data.categories?.length ? (
                <div className="w-full h-[260px]">
                  <ResponsiveContainer width="100%" height={260} minWidth={0}>
                    <BarChart data={data.categories.slice(0, 12)} layout="vertical" margin={{ left: 10, right: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" horizontal={false} />
                      <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis type="category" dataKey="name" width={135} tick={{ fontSize: 11, fill: '#14213D' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={csatTooltip} />
                      <Bar dataKey="avg_csat" name="Avg CSAT" fill="#2563EB" radius={[0, 6, 6, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[260px] flex items-center justify-center text-xs text-[#64748B]">Category column not mapped.</div>
              )}
            </ChartCard>

            {/* 3. Agent performance comparisons (sample-guarded) */}
            <ChartCard
              title={`3. Reliable Agent Performance (n ≥ ${minAgentSamples})`}
              subtitle={`Top & lowest reliable agents (${data.agents.reliable_count} eligible, ${data.agents.low_sample_count} excluded)`}
              exportName="intel_agent_comparison"
            >
              {agentChartData.length ? (
                <div className="w-full h-[280px]">
                  <ResponsiveContainer width="100%" height={280} minWidth={0}>
                    <BarChart data={agentChartData} layout="vertical" margin={{ left: 20, right: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" horizontal={false} />
                      <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis type="category" dataKey="label" width={150} tick={{ fontSize: 10, fill: '#14213D' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={csatTooltip} />
                      <Bar dataKey="avg_csat" name="Avg CSAT" fill="#102A56" radius={[0, 6, 6, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[280px] flex items-center justify-center text-xs text-[#64748B]">
                  No agents meet the n ≥ {minAgentSamples} sample threshold.
                </div>
              )}
            </ChartCard>

            {/* 4. Agent shift analysis */}
            <ChartCard
              title="4. Agent Shift Analysis"
              subtitle="Avg CSAT and interaction counts across work shifts"
              exportName="intel_shift_analysis"
            >
              {data.shifts?.length ? (
                <div className="w-full h-[280px]">
                  <ResponsiveContainer width="100%" height={280} minWidth={0}>
                    <ComposedChart data={data.shifts}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis yAxisId="left" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11, fill: '#2563EB' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar yAxisId="right" dataKey="interaction_count" name="Interactions (n)" fill="#60A5FA" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      <Line yAxisId="left" type="monotone" dataKey="avg_csat" name="Avg CSAT" stroke="#102A56" strokeWidth={2.5} isAnimationActive={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[280px] flex items-center justify-center text-xs text-[#64748B]">Agent shift column not mapped.</div>
              )}
            </ChartCard>

            {/* 5. Tenure bucket analysis */}
            <ChartCard
              title="5. Tenure Bucket Analysis"
              subtitle="Avg CSAT and interaction volume by agent tenure"
              exportName="intel_tenure_analysis"
            >
              {data.tenures?.length ? (
                <div className="w-full h-[265px]">
                  <ResponsiveContainer width="100%" height={265} minWidth={0}>
                    <ComposedChart data={data.tenures}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis yAxisId="left" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11, fill: '#2563EB' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar yAxisId="right" dataKey="interaction_count" name="Interactions (n)" fill="#93C5FD" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      <Line yAxisId="left" type="monotone" dataKey="avg_csat" name="Avg CSAT" stroke="#2563EB" strokeWidth={2.5} isAnimationActive={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">Tenure bucket column not mapped.</div>
              )}
            </ChartCard>

            {/* 6. Product category satisfaction */}
            <ChartCard
              title="6. Product Category Satisfaction"
              subtitle="Average CSAT and interaction volume across product categories"
              exportName="intel_product_csat"
            >
              {data.products?.length ? (
                <div className="w-full h-[265px]">
                  <ResponsiveContainer width="100%" height={265} minWidth={0}>
                    <BarChart data={data.products.slice(0, 10)} margin={{ bottom: 26 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                      <XAxis dataKey="name" tick={{ fontSize: 10, fill: '#64748B' }} interval={0} angle={-20} textAnchor="end" height={50} />
                      <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} formatter={csatTooltip} />
                      <Bar dataKey="avg_csat" name="Avg CSAT" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">Product category column not mapped.</div>
              )}
            </ChartCard>

            {/* 7. Handling time versus satisfaction */}
            <ChartCard
              title="7. Handling Time vs Satisfaction"
              subtitle={
                data.handling_time_vs_csat?.available
                  ? `Spearman ρ = ${data.handling_time_vs_csat.spearman_corr} (n=${data.handling_time_vs_csat.valid_count.toLocaleString()})`
                  : 'Handling duration across CSAT scores'
              }
              exportName="intel_handling_vs_csat"
            >
              {data.handling_time_vs_csat?.available ? (
                <div className="w-full h-[265px]">
                  <ResponsiveContainer width="100%" height={265} minWidth={0}>
                    <BarChart data={data.handling_time_vs_csat.by_csat}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                      <XAxis dataKey="csat" tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar dataKey="avg_handling_time" name="Mean Handling Time" fill="#2563EB" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      <Bar dataKey="median_handling_time" name="Median Handling Time" fill="#60A5FA" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[265px] flex items-center justify-center text-xs text-[#64748B]">
                  Handling time or CSAT column unavailable.
                </div>
              )}
            </ChartCard>

            {/* 8. Customer sentiment distribution */}
            <ChartCard
              title="8. Customer Sentiment Distribution"
              subtitle={
                data.feedback_nlp?.available
                  ? `${data.feedback_nlp.evaluated_sample_size.toLocaleString()} evaluated remarks (${data.feedback_nlp.method})`
                  : 'Customer feedback sentiment'
              }
              exportName="intel_sentiment_dist"
            >
              {data.feedback_nlp?.available ? (
                <div className="w-full h-[265px]">
                  <ResponsiveContainer width="100%" height={265} minWidth={0}>
                    <PieChart>
                      <Pie
                        data={data.feedback_nlp.sentiment_distribution}
                        dataKey="count"
                        nameKey="sentiment"
                        cx="50%"
                        cy="48%"
                        innerRadius={54}
                        outerRadius={86}
                        paddingAngle={3}
                        isAnimationActive={false}
                      >
                        {data.feedback_nlp.sentiment_distribution.map((s: any) => (
                          <Cell key={s.sentiment} fill={SENTIMENT_COLORS[s.sentiment] || '#2563EB'} />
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
                  Customer remarks unavailable for sentiment analysis.
                </div>
              )}
            </ChartCard>
          </div>
        </div>
      )}

      {activeTab === 'channels' && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <ChartCard title="Volume by Service Channel" exportName="intel_channel_vol">
              <div className="w-full h-[240px]">
                <ResponsiveContainer width="100%" height={240} minWidth={0}>
                  <BarChart data={data.channels}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="interaction_count" name="Interactions" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>

            <ChartCard title="Average CSAT by Service Channel" exportName="intel_channel_csat">
              <div className="w-full h-[240px]">
                <ResponsiveContainer width="100%" height={240} minWidth={0}>
                  <BarChart data={data.channels}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} formatter={csatTooltip} />
                    <Bar dataKey="avg_csat" name="Avg CSAT" fill="#102A56" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          </div>
          {renderDimTable('Service Channel Performance Breakdown', data.channels, 'Channel')}
        </div>
      )}

      {activeTab === 'categories' && (
        <div className="space-y-5">
          {data.complaint_trends?.length > 0 && (
            <ChartCard title="Top Complaint Category Trends Over Time" exportName="complaint_trends">
              <div className="w-full h-[260px]">
                <ResponsiveContainer width="100%" height={260} minWidth={0}>
                  <LineChart data={data.complaint_trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                    <XAxis dataKey="period" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    {Object.keys(data.complaint_trends[0])
                      .filter((k) => k !== 'period')
                      .map((catKey, i) => (
                        <Line
                          key={catKey}
                          type="monotone"
                          dataKey={catKey}
                          stroke={['#2563EB', '#102A56', '#60A5FA', '#16A34A', '#D97706'][i % 5]}
                          strokeWidth={2}
                          dot={false}
                          isAnimationActive={false}
                        />
                      ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          )}
          {renderDimTable('Main Issue Categories', data.categories, 'Category')}
          {renderDimTable('Issue Subcategories (Top 40)', data.subcategories, 'Sub-category')}
        </div>
      )}

      {activeTab === 'agents' && (
        <div className="space-y-5">
          <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs text-[#14213D]">
              <ShieldAlert className="w-4 h-4 text-[#D97706]" />
              <span>
                <b>Sample-Size Reliability Guard:</b> Agents with fewer than <b>{minAgentSamples}</b> interactions are separated from performance rankings to avoid small-sample statistical distortion.
              </span>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <label className="font-semibold text-[#64748B]">Min Interactions:</label>
              <input
                type="number"
                min={1}
                max={500}
                value={minAgentSamples}
                onChange={(e) => setMinAgentSamples(Math.max(1, Number(e.target.value) || 20))}
                className="w-20 px-2.5 py-1 border border-[#E5EAF3] rounded-lg tabular-nums"
              />
            </div>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {renderDimTable('Shift Comparison', data.shifts, 'Agent Shift')}
            {renderDimTable('Tenure Bucket Comparison', data.tenures, 'Tenure Bucket')}
          </div>

          {renderDimTable(
            `Statistically Reliable Agents (n ≥ ${minAgentSamples} — ${data.agents.reliable_count} agents)`,
            data.agents.reliable,
            'Agent Name'
          )}

          {data.agents.low_sample?.length > 0 && (
            <Card className="p-5">
              <div className="flex items-center gap-2 mb-2">
                <h3 className="text-sm font-display font-bold text-[#102A56]">
                  Low-Sample Agents Excluded from Ranking ({data.agents.low_sample_count})
                </h3>
                <Badge tone="warning">Unreliable n &lt; {minAgentSamples}</Badge>
              </div>
              <p className="text-xs text-[#64748B] mb-3">
                Displayed solely for transparency with interaction counts; do not use for performance ranking.
              </p>
              <div className="flex flex-wrap gap-2">
                {data.agents.low_sample.slice(0, 24).map((ag: any) => (
                  <Badge key={ag.name} tone="neutral">
                    {ag.name}: n={ag.interaction_count}, avg={ag.avg_csat ?? '—'}
                  </Badge>
                ))}
              </div>
            </Card>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {renderDimTable('Supervisors Overview', data.supervisors, 'Supervisor')}
            {renderDimTable('Managers Overview', data.managers, 'Manager')}
          </div>
        </div>
      )}

      {activeTab === 'products' && (
        <div className="space-y-5">
          {data.price_vs_csat?.available && (
            <ChartCard
              title="Item Price Tier vs Average CSAT"
              subtitle={`Spearman rank correlation ρ = ${data.price_vs_csat.spearman_corr}`}
              exportName="price_vs_csat"
            >
              <div className="w-full h-[240px]">
                <ResponsiveContainer width="100%" height={240} minWidth={0}>
                  <BarChart data={data.price_vs_csat.tiers}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                    <XAxis dataKey="price_tier" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="avg_csat" name="Avg CSAT" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          )}
          {renderDimTable('Product Category Satisfaction Breakdown', data.products, 'Product Category')}
        </div>
      )}

      {activeTab === 'nlp' && (
        <div className="space-y-5">
          {!data.feedback_nlp?.available ? (
            <AlertBanner tone="info">{data.feedback_nlp?.reason || 'No text feedback column mapped.'}</AlertBanner>
          ) : (
            <>
              <AlertBanner tone="info" title={`NLP Engine: ${data.feedback_nlp.method}`}>
                Evaluated {data.feedback_nlp.evaluated_sample_size.toLocaleString()} non-empty remarks (out of{' '}
                {data.feedback_nlp.total_non_empty_remarks.toLocaleString()}). {data.feedback_nlp.causation_note}
              </AlertBanner>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                <ChartCard title="Feedback Sentiment Distribution" exportName="nlp_sentiment">
                  <div className="w-full h-[240px]">
                    <ResponsiveContainer width="100%" height={240} minWidth={0}>
                      <PieChart>
                        <Pie
                          data={data.feedback_nlp.sentiment_distribution}
                          dataKey="count"
                          nameKey="sentiment"
                          innerRadius={55}
                          outerRadius={90}
                          isAnimationActive={false}
                        >
                          {data.feedback_nlp.sentiment_distribution.map((s: any) => (
                            <Cell key={s.sentiment} fill={SENTIMENT_COLORS[s.sentiment] || '#2563EB'} />
                          ))}
                        </Pie>
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Legend wrapperStyle={{ fontSize: '12px' }} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                </ChartCard>

                <ChartCard title="Sentiment vs Actual CSAT Score" exportName="nlp_vs_csat">
                  <div className="w-full h-[240px]">
                    <ResponsiveContainer width="100%" height={240} minWidth={0}>
                      <BarChart data={data.feedback_nlp.sentiment_vs_csat}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                        <XAxis dataKey="sentiment" tick={{ fontSize: 12, fill: '#64748B' }} />
                        <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Bar dataKey="avg_csat" name="Avg CSAT" fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </ChartCard>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                <Card className="p-5">
                  <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">Top Negative Complaint Terms</h3>
                  <div className="flex flex-wrap gap-1.5">
                    {(data.feedback_nlp.negative_keywords || []).map((k: any) => (
                      <Badge key={k.term} tone="critical">
                        {k.term} ({k.count})
                      </Badge>
                    ))}
                  </div>
                </Card>

                <Card className="p-5">
                  <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">Frequent Phrases (Bigrams/Trigrams)</h3>
                  <div className="flex flex-wrap gap-1.5">
                    {(data.feedback_nlp.top_phrases || []).map((p: any) => (
                      <Badge key={p.phrase} tone="blue">
                        {p.phrase} ({p.count})
                      </Badge>
                    ))}
                  </div>
                </Card>

                <Card className="p-5">
                  <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">Discovered Feedback Topics (NMF)</h3>
                  <div className="space-y-2">
                    {(data.feedback_nlp.topics || []).map((t: any) => (
                      <div key={t.topic_id} className="text-xs p-2 rounded-lg bg-[#F8FAFF] border border-[#E5EAF3]">
                        <div className="font-semibold text-[#102A56]">
                          Topic {t.topic_id} ({t.document_count} remarks)
                        </div>
                        <div className="text-[#64748B] mt-0.5">{t.keywords.join(', ')}</div>
                      </div>
                    ))}
                  </div>
                </Card>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
};
