import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  Area,
  AreaChart,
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
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BarChart3, Database, RotateCcw, Sparkles, Wand2 } from 'lucide-react';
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

const COLORS = ['#2563EB', '#60A5FA', '#102A56', '#3B82F6', '#93C5FD', '#1D4ED8', '#0EA5E9'];
const TOOLTIP_STYLE = {
  backgroundColor: '#FFFFFF',
  border: '1px solid #E5EAF3',
  borderRadius: '10px',
  boxShadow: '0 8px 20px rgba(16, 42, 86, 0.08)',
  fontSize: '12px',
  color: '#14213D',
};

export const ExploratoryDataAnalysis: React.FC = () => {
  const { activeDatasetId, activeDetail, filters, datasetVersion, defaultStatus, refreshDefaultDataset } = useWorkspace();
  const [tab, setTab] = useState<'overview' | 'numerical' | 'categorical' | 'correlations' | 'builder'>('overview');

  // Interactive EDA selectors
  const [selectedCsatNumFeat, setSelectedCsatNumFeat] = useState<string>('');
  const [scatterX, setScatterX] = useState<string>('');
  const [scatterY, setScatterY] = useState<string>('');
  const [scatterData, setScatterData] = useState<any>(null);

  // Visualization Builder state
  const [chartType, setChartType] = useState('bar');
  const [xCol, setXCol] = useState('');
  const [yCol, setYCol] = useState('');
  const [groupCol, setGroupCol] = useState('');
  const [agg, setAgg] = useState('mean');
  const [dateGranularity, setDateGranularity] = useState('auto');

  const { data: eda, isLoading } = useQuery({
    queryKey: ['eda', activeDatasetId, filters],
    queryFn: () => api.getEda(activeDatasetId!, filters),
    enabled: Boolean(activeDatasetId),
  });

  const allCols = activeDetail?.profile.columns || [];
  const numCols = allCols.filter((c) => c.inferred_dtype === 'numerical');

  const customChartMut = useMutation({
    mutationFn: (payload: any) => api.buildCustomChart(activeDatasetId!, payload),
  });

  // Initialize builder & scatter selectors cleanly from real dataset columns
  useEffect(() => {
    if (!allCols.length) return;
    if (!xCol) {
      const cat = allCols.find((c) => c.inferred_dtype === 'categorical');
      const num = allCols.find((c) => c.inferred_dtype === 'numerical');
      setXCol(cat?.name || num?.name || allCols[0].name);
      if (num && cat) {
        setYCol(num.name);
      }
    }
    if (numCols.length >= 2 && (!scatterX || !scatterY)) {
      setScatterX(numCols[0].name);
      setScatterY(numCols[1].name);
    }
  }, [allCols, numCols, xCol, scatterX, scatterY]);

  useEffect(() => {
    if (eda?.csat_vs_numerical?.length && !selectedCsatNumFeat) {
      setSelectedCsatNumFeat(eda.csat_vs_numerical[0].feature);
    }
    if (eda?.numerical_scatter_default && !scatterData) {
      setScatterData(eda.numerical_scatter_default);
    }
  }, [eda, selectedCsatNumFeat, scatterData]);

  // Auto-generate initial Visualization Builder preview when user visits Builder tab
  useEffect(() => {
    if (tab === 'builder' && activeDatasetId && !customChartMut.data && !customChartMut.isPending && eda?.recommended_charts?.length) {
      const rec = eda.recommended_charts[0];
      setChartType(rec.chart_type);
      setXCol(rec.x_column);
      setYCol(rec.y_column || '');
      setGroupCol(rec.group_column || '');
      setAgg(rec.agg || 'mean');
      customChartMut.mutate({
        dataset_version: datasetVersion,
        chart_type: rec.chart_type,
        x_column: rec.x_column,
        y_column: rec.y_column || null,
        group_column: rec.group_column || null,
        agg: rec.agg || 'mean',
        date_granularity: dateGranularity,
        filters,
      });
    }
  }, [tab, activeDatasetId, eda]);

  const handleLoadScatterPair = async (x: string, y: string) => {
    setScatterX(x);
    setScatterY(y);
    if (!activeDatasetId || !x || !y) return;
    try {
      const res = await api.buildCustomChart(activeDatasetId, {
        dataset_version: datasetVersion,
        chart_type: 'scatter',
        x_column: x,
        y_column: y,
        filters,
      });
      setScatterData(res);
    } catch {
      // handled gracefully
    }
  };

  if (!activeDatasetId) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={Database}
        title="No Dataset Available for EDA"
        description="Wait for the default Google Drive dataset to sync or upload a custom CSV in Dataset Management."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  if (isLoading) {
    return <div className="py-12 text-center text-sm text-[#64748B]">Computing exploratory statistical diagnostics...</div>;
  }

  if (!eda || eda.empty) {
    return (
      <EmptyState
        icon={BarChart3}
        title="No Data Matches Active Filters"
        description="Reset or adjust your filters above to inspect distributions and correlations."
      />
    );
  }

  const renderCorrMatrix = (title: string, matrixData: { columns: string[]; matrix: (number | null)[][] } | null) => {
    if (!matrixData) {
      return (
        <Card className="p-5">
          <h3 className="text-sm font-display font-bold text-[#102A56]">{title}</h3>
          <p className="text-xs text-[#64748B] mt-2">Requires at least two eligible columns.</p>
        </Card>
      );
    }
    return (
      <Card className="p-5">
        <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">{title}</h3>
        <div className="overflow-x-auto">
          <table className="text-xs border-collapse w-full">
            <thead>
              <tr>
                <th className="p-1.5" />
                {matrixData.columns.map((c) => (
                  <th key={c} className="p-1.5 font-semibold text-[#102A56] max-w-[95px] truncate" title={c}>
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {matrixData.columns.map((rowName, rIdx) => (
                <tr key={rowName}>
                  <td className="p-1.5 font-semibold text-[#102A56] max-w-[120px] truncate" title={rowName}>
                    {rowName}
                  </td>
                  {matrixData.matrix[rIdx].map((val, cIdx) => {
                    const absV = val !== null ? Math.abs(val) : 0;
                    const bg =
                      val === null
                        ? '#F8FAFC'
                        : val >= 0
                        ? `rgba(37, 99, 235, ${0.08 + absV * 0.55})`
                        : `rgba(220, 38, 38, ${0.08 + absV * 0.45})`;
                    return (
                      <td
                        key={cIdx}
                        title={`${rowName} vs ${matrixData.columns[cIdx]}: ${val ?? 'N/A'}`}
                        style={{ backgroundColor: bg }}
                        className="p-2 text-center border border-white tabular-nums font-medium text-[#14213D]"
                      >
                        {val !== null ? val.toFixed(2) : '—'}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    );
  };

  const renderBuiltChart = (payload: any) => {
    if (!payload || payload.empty) {
      return (
        <div className="h-[310px] flex items-center justify-center text-xs text-[#64748B]">
          No chart data available for this selection under current filters.
        </div>
      );
    }

    if (payload.chart_type === 'histogram') {
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <BarChart data={payload.data} barCategoryGap={2}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
            <XAxis dataKey="bin" tick={{ fontSize: 10, fill: '#64748B' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Bar dataKey="count" name="Count" fill="#2563EB" radius={[4, 4, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'grouped_bar') {
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <BarChart data={payload.data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
            <XAxis dataKey="category" tick={{ fontSize: 11, fill: '#64748B' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Legend wrapperStyle={{ fontSize: '12px' }} />
            {(payload.groups || []).map((g: string, idx: number) => (
              <Bar
                key={g}
                dataKey={g}
                fill={COLORS[idx % COLORS.length]}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'bar' || payload.chart_type === 'countplot') {
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <BarChart data={payload.data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
            <XAxis dataKey="category" tick={{ fontSize: 10, fill: '#64748B' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Bar dataKey="value" name={payload.agg || 'Value'} fill="#2563EB" radius={[6, 6, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'donut' || payload.chart_type === 'pie') {
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <PieChart>
            <Pie
              data={payload.data}
              dataKey="value"
              nameKey="category"
              cx="50%"
              cy="48%"
              innerRadius={payload.chart_type === 'donut' ? 60 : 0}
              outerRadius={105}
              paddingAngle={2}
              isAnimationActive={false}
            >
              {payload.data.map((_: any, i: number) => (
                <Cell key={i} fill={COLORS[i % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Legend wrapperStyle={{ fontSize: '12px' }} />
          </PieChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'scatter') {
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
            <XAxis type="number" dataKey="x" name={payload.x_column} tick={{ fontSize: 11, fill: '#64748B' }} />
            <YAxis type="number" dataKey="y" name={payload.y_column} tick={{ fontSize: 11, fill: '#64748B' }} />
            <Tooltip cursor={{ strokeDasharray: '3 3' }} contentStyle={TOOLTIP_STYLE} />
            <Scatter name={`${payload.x_column} vs ${payload.y_column}`} data={payload.data} fill="#2563EB" isAnimationActive={false} />
          </ScatterChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'timeseries' || payload.chart_type === 'line' || payload.chart_type === 'area') {
      const isMulti = Boolean(payload.groups?.length);
      if (payload.chart_type === 'area' && !isMulti) {
        return (
          <ResponsiveContainer width="100%" height={310} minWidth={0}>
            <AreaChart data={payload.data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
              <XAxis dataKey="period" tick={{ fontSize: 11, fill: '#64748B' }} />
              <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Area type="monotone" dataKey="value" stroke="#2563EB" fill="#60A5FA" fillOpacity={0.25} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        );
      }
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <LineChart data={payload.data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
            <XAxis dataKey="period" tick={{ fontSize: 11, fill: '#64748B' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Legend wrapperStyle={{ fontSize: '12px' }} />
            {isMulti ? (
              payload.groups.map((g: string, idx: number) => (
                <Line
                  key={g}
                  type="monotone"
                  dataKey={g}
                  stroke={COLORS[idx % COLORS.length]}
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              ))
            ) : (
              <Line type="monotone" dataKey="value" stroke="#2563EB" strokeWidth={2.5} dot={{ r: 3 }} isAnimationActive={false} />
            )}
          </LineChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'boxplot' || payload.chart_type === 'violin') {
      return (
        <ResponsiveContainer width="100%" height={310} minWidth={0}>
          <ComposedChart data={payload.data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
            <XAxis dataKey="group" tick={{ fontSize: 11, fill: '#64748B' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Legend wrapperStyle={{ fontSize: '12px' }} />
            <Bar dataKey="q1" name="Q1 (25th)" fill="#93C5FD" radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="median" name="Median" fill="#2563EB" radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="q3" name="Q3 (75th)" fill="#102A56" radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Line type="monotone" dataKey="whisker_high" name="Upper Whisker" stroke="#D97706" strokeWidth={2} isAnimationActive={false} />
            <Line type="monotone" dataKey="whisker_low" name="Lower Whisker" stroke="#64748B" strokeWidth={2} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      );
    }

    if (payload.chart_type === 'heatmap') {
      return (
        <div className="overflow-x-auto max-h-[300px]">
          <table className="text-xs border-collapse w-full">
            <thead>
              <tr>
                <th className="p-2 text-left text-[#64748B]">
                  {payload.y_column} \ {payload.x_column}
                </th>
                {payload.x_labels.map((xl: string) => (
                  <th key={xl} className="p-2 text-[#102A56] font-semibold">
                    {xl}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {payload.y_labels.map((yl: string) => (
                <tr key={yl}>
                  <td className="p-2 font-semibold text-[#102A56]">{yl}</td>
                  {payload.x_labels.map((xl: string) => {
                    const cell = payload.data.find((d: any) => d.x === xl && d.y === yl);
                    const cnt = cell?.count || 0;
                    const maxC = Math.max(1, ...payload.data.map((d: any) => d.count));
                    const alpha = 0.06 + (cnt / maxC) * 0.65;
                    return (
                      <td
                        key={xl}
                        style={{ backgroundColor: `rgba(37, 99, 235, ${alpha})` }}
                        className="p-2 text-center border border-white tabular-nums font-medium"
                      >
                        {cnt}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    return null;
  };

  const activeCsatScatter =
    (eda.csat_vs_numerical || []).find((s: any) => s.feature === selectedCsatNumFeat) ||
    eda.csat_vs_numerical?.[0];

  const chartPayload = customChartMut.data;

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Exploratory Data Analysis & Visualization Studio"
        subtitle={`Dynamic statistical profiling across ${eda.row_count.toLocaleString()} rows and ${eda.col_count} columns.`}
        actions={
          <Button size="sm" variant={tab === 'builder' ? 'secondary' : 'primary'} onClick={() => setTab('builder')}>
            <Wand2 className="w-3.5 h-3.5" />
            Visualization Builder
          </Button>
        }
      />

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-[#E5EAF3] pb-3">
        {[
          { id: 'overview', label: 'Key EDA Charts (Missing, Time & CSAT)' },
          { id: 'numerical', label: `Numerical & Box Plots (${eda.numerical.length})` },
          { id: 'categorical', label: `Categorical & Proportions (${eda.categorical.length})` },
          { id: 'correlations', label: 'Correlations & Scatter' },
          { id: 'builder', label: 'Interactive Visualization Builder' },
        ].map((t) => (
          <Button
            key={t.id}
            size="sm"
            variant={tab === t.id ? 'primary' : 'outline'}
            onClick={() => setTab(t.id as any)}
          >
            {t.label}
          </Button>
        ))}
      </div>

      {/* TAB 1: KEY EDA VISUALIZATIONS (Missing values, Time-based line chart, Channel vs CSAT grouped bar, CSAT vs Numerical scatter) */}
      {tab === 'overview' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* Missing Value Analysis — Bar chart */}
          <ChartCard
            title="Missing Value Analysis (% Missing per Column)"
            subtitle={`${eda.quality.missing_columns?.length || 0} columns contain missing values`}
            exportName="eda_missing_values"
          >
            {eda.quality.missing_columns?.length ? (
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height={270} minWidth={0}>
                  <BarChart
                    data={eda.quality.missing_columns.slice(0, 12)}
                    layout="vertical"
                    margin={{ top: 6, right: 20, left: 10, bottom: 6 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" horizontal={false} />
                    <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis type="category" dataKey="column" width={135} tick={{ fontSize: 11, fill: '#14213D' }} />
                    <Tooltip
                      contentStyle={TOOLTIP_STYLE}
                      formatter={(val: any, _name: any, item: any) => [
                        `${val}% (${Number(item?.payload?.missing_count || 0).toLocaleString()} missing)`,
                        'Missing Rate',
                      ]}
                    />
                    <Bar dataKey="missing_pct" name="Missing %" fill="#2563EB" radius={[0, 6, 6, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[270px] flex items-center justify-center text-xs text-[#16A34A] font-medium">
                Zero missing values detected in filtered dataset!
              </div>
            )}
          </ChartCard>

          {/* Time-based Analysis — Line chart */}
          <ChartCard
            title="Time-Based Interaction & Target Trend"
            subtitle={
              eda.time_series
                ? `Column: ${eda.time_series.source_column} (${eda.time_series.granularity})`
                : 'Timeline analysis'
            }
            exportName="eda_time_series"
          >
            {eda.time_series?.data?.length ? (
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height={270} minWidth={0}>
                  <LineChart data={eda.time_series.data}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                    <XAxis dataKey="period" tick={{ fontSize: 10, fill: '#64748B' }} minTickGap={18} />
                    <YAxis yAxisId="left" tick={{ fontSize: 11, fill: '#64748B' }} />
                    {eda.time_series.data[0]?.avg_target !== null && (
                      <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11, fill: '#102A56' }} />
                    )}
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="interactions"
                      name="Interactions"
                      stroke="#2563EB"
                      strokeWidth={2.5}
                      dot={false}
                      isAnimationActive={false}
                    />
                    {eda.time_series.data[0]?.avg_target !== null && (
                      <Line
                        yAxisId="right"
                        type="monotone"
                        dataKey="avg_target"
                        name="Avg CSAT"
                        stroke="#102A56"
                        strokeWidth={2}
                        dot={false}
                        isAnimationActive={false}
                      />
                    )}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[270px] flex items-center justify-center text-xs text-[#64748B]">
                No valid datetime column available.
              </div>
            )}
          </ChartCard>

          {/* Channel versus CSAT — Grouped Bar Chart */}
          <ChartCard
            title="Channel vs CSAT (Grouped High vs Low Satisfaction %)"
            subtitle="Comparing high-satisfaction and low-satisfaction share across service channels"
            exportName="eda_channel_vs_csat"
          >
            {eda.domain_relationships?.channel_vs_csat?.length ? (
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height={270} minWidth={0}>
                  <BarChart data={eda.domain_relationships.channel_vs_csat}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                    <XAxis dataKey="group" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis unit="%" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Bar dataKey="high_csat_pct" name="High CSAT %" fill="#2563EB" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    <Bar dataKey="low_csat_pct" name="Low CSAT %" fill="#60A5FA" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[270px] flex items-center justify-center text-xs text-[#64748B]">
                Requires mapped Channel and numerical CSAT target columns.
              </div>
            )}
          </ChartCard>

          {/* CSAT versus Numerical Features — Scatter Plot */}
          <ChartCard
            title="CSAT vs Numerical Feature (Scatter Plot)"
            subtitle={
              activeCsatScatter
                ? `Spearman ρ = ${activeCsatScatter.spearman_rho} (n=${activeCsatScatter.sample_size.toLocaleString()})`
                : 'Numerical relationship with target'
            }
            exportName="eda_csat_vs_numerical"
            headerRight={
              eda.csat_vs_numerical?.length > 1 && (
                <select
                  value={selectedCsatNumFeat}
                  onChange={(e) => setSelectedCsatNumFeat(e.target.value)}
                  className="px-2 py-1 text-xs border border-[#E5EAF3] rounded-lg bg-white"
                >
                  {eda.csat_vs_numerical.map((s: any) => (
                    <option key={s.feature} value={s.feature}>
                      {s.feature}
                    </option>
                  ))}
                </select>
              )
            }
          >
            {activeCsatScatter?.points?.length ? (
              <div className="w-full h-[270px]">
                <ResponsiveContainer width="100%" height={270} minWidth={0}>
                  <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                    <XAxis type="number" dataKey="x" name={activeCsatScatter.feature} tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis type="number" dataKey="y" name={activeCsatScatter.target_column} tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip cursor={{ strokeDasharray: '3 3' }} contentStyle={TOOLTIP_STYLE} />
                    <Scatter
                      name={`${activeCsatScatter.feature} vs ${activeCsatScatter.target_column}`}
                      data={activeCsatScatter.points}
                      fill="#2563EB"
                      isAnimationActive={false}
                    />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[270px] flex items-center justify-center text-xs text-[#64748B]">
                Requires at least one non-target numerical feature paired with CSAT.
              </div>
            )}
          </ChartCard>
        </div>
      )}

      {/* TAB 2: NUMERICAL HISTOGRAMS & OUTLIER BOX PLOTS */}
      {tab === 'numerical' && (
        <div className="space-y-5">
          {eda.numerical.length === 0 ? (
            <AlertBanner tone="info">No numerical columns detected in this dataset.</AlertBanner>
          ) : (
            <>
              <Card className="p-5 overflow-x-auto">
                <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">
                  Comprehensive Numerical Statistics
                </h3>
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-[#E5EAF3] text-[#64748B]">
                      <th className="py-2 pr-3">Column</th>
                      <th className="py-2 px-2">Mean</th>
                      <th className="py-2 px-2">Median</th>
                      <th className="py-2 px-2">Mode</th>
                      <th className="py-2 px-2">Std</th>
                      <th className="py-2 px-2">Min / Max</th>
                      <th className="py-2 px-2">Q25 / Q75</th>
                      <th className="py-2 px-2">Skew / Kurt</th>
                      <th className="py-2 pl-2">IQR / Z Outliers</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E5EAF3] tabular-nums">
                    {eda.numerical.map((n: any) =>
                      n.empty ? null : (
                        <tr key={n.column} className="hover:bg-slate-50">
                          <td className="py-2.5 pr-3 font-semibold text-[#102A56]">{n.column}</td>
                          <td className="py-2.5 px-2">{n.mean}</td>
                          <td className="py-2.5 px-2">{n.median}</td>
                          <td className="py-2.5 px-2">{n.mode ?? '—'}</td>
                          <td className="py-2.5 px-2">{n.std}</td>
                          <td className="py-2.5 px-2">
                            {n.min} / {n.max}
                          </td>
                          <td className="py-2.5 px-2">
                            {n.q25} / {n.q75}
                          </td>
                          <td className="py-2.5 px-2">
                            {n.skewness} / {n.kurtosis}
                          </td>
                          <td className="py-2.5 pl-2">
                            <Badge tone={n.outlier_iqr_count > 0 ? 'warning' : 'neutral'}>
                              {n.outlier_iqr_count} / {n.outlier_zscore_count}
                            </Badge>
                          </td>
                        </tr>
                      )
                    )}
                  </tbody>
                </table>
              </Card>

              {/* Outlier Detection Box Plot Chart per Numerical Column */}
              {eda.boxplots?.length > 0 && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                  {eda.boxplots.map((bp: any) => {
                    const boxSeries = [
                      {
                        metric: bp.column,
                        whisker_low: bp.whisker_low,
                        q1: bp.q1,
                        median: bp.median,
                        q3: bp.q3,
                        whisker_high: bp.whisker_high,
                      },
                    ];
                    return (
                      <ChartCard
                        key={`bp_${bp.column}`}
                        title={`Outlier Detection Box Summary: ${bp.column}`}
                        subtitle={`IQR=${bp.iqr} • ${bp.outlier_iqr_count} IQR outliers • ${bp.outlier_zscore_count} Z-score outliers`}
                        exportName={`boxplot_${bp.column}`}
                      >
                        <div className="w-full h-[230px]">
                          <ResponsiveContainer width="100%" height={230} minWidth={0}>
                            <BarChart data={boxSeries} margin={{ top: 10, right: 16, left: 0, bottom: 5 }}>
                              <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                              <XAxis dataKey="metric" tick={{ fontSize: 11, fill: '#102A56' }} />
                              <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                              <Tooltip contentStyle={TOOLTIP_STYLE} />
                              <Legend wrapperStyle={{ fontSize: '11px' }} />
                              <Bar dataKey="whisker_low" name="Lower Fence" fill="#CBD5E1" isAnimationActive={false} />
                              <Bar dataKey="q1" name="Q1 (25%)" fill="#93C5FD" isAnimationActive={false} />
                              <Bar dataKey="median" name="Median" fill="#2563EB" isAnimationActive={false} />
                              <Bar dataKey="q3" name="Q3 (75%)" fill="#60A5FA" isAnimationActive={false} />
                              <Bar dataKey="whisker_high" name="Upper Fence" fill="#102A56" isAnimationActive={false} />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      </ChartCard>
                    );
                  })}
                </div>
              )}

              {/* Numerical Histograms */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                {eda.numerical.slice(0, 6).map((n: any) =>
                  n.empty ? null : (
                    <ChartCard
                      key={n.column}
                      title={`${n.column} Histogram`}
                      subtitle={`Mean ${n.mean} • Median ${n.median} • IQR ${n.iqr}`}
                      exportName={`hist_${n.column}`}
                    >
                      <div className="w-full h-[240px]">
                        <ResponsiveContainer width="100%" height={240} minWidth={0}>
                          <BarChart data={n.histogram} barCategoryGap={2}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" vertical={false} />
                            <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#64748B' }} />
                            <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                            <Tooltip contentStyle={TOOLTIP_STYLE} />
                            <Bar dataKey="count" name="Frequency" fill="#2563EB" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    </ChartCard>
                  )
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB 3: CATEGORICAL BAR & DONUT CHARTS */}
      {tab === 'categorical' && (
        <div className="space-y-5">
          {eda.categorical.map((c: any) =>
            c.empty ? null : (
              <Card key={c.column} className="p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                  <div>
                    <h3 className="text-sm font-display font-bold text-[#102A56]">{c.column}</h3>
                    <p className="text-xs text-[#64748B]">
                      {c.unique_count} unique • {c.rare_count} rare categories (&lt;1% or ≤3 rows)
                    </p>
                  </div>
                  {c.most_frequent && (
                    <Badge tone="blue">
                      Top: {c.most_frequent.category} ({c.most_frequent.pct}%)
                    </Badge>
                  )}
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className="w-full h-[240px]">
                    <ResponsiveContainer width="100%" height={240} minWidth={0}>
                      <BarChart data={c.top_categories.slice(0, 8)} layout="vertical" margin={{ left: 10, right: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 10, fill: '#64748B' }} />
                        <YAxis type="category" dataKey="category" width={120} tick={{ fontSize: 10, fill: '#14213D' }} />
                        <Tooltip contentStyle={TOOLTIP_STYLE} />
                        <Bar dataKey="count" name="Count" fill="#2563EB" radius={[0, 4, 4, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="w-full h-[240px]">
                    <ResponsiveContainer width="100%" height={240} minWidth={0}>
                      <PieChart>
                        <Pie
                          data={c.top_categories.slice(0, 6)}
                          dataKey="count"
                          nameKey="category"
                          cx="50%"
                          cy="48%"
                          innerRadius={45}
                          outerRadius={78}
                          paddingAngle={2}
                          isAnimationActive={false}
                        >
                          {c.top_categories.slice(0, 6).map((_: any, idx: number) => (
                            <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={TOOLTIP_STYLE}
                          formatter={(val: any, name: any, item: any) => [
                            `${Number(val).toLocaleString()} (${item?.payload?.pct ?? 0}%)`,
                            name,
                          ]}
                        />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </Card>
            )
          )}
        </div>
      )}

      {/* TAB 4: CORRELATIONS & NUMERICAL SCATTER */}
      {tab === 'correlations' && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            {renderCorrMatrix('Pearson Linear Correlation Heatmap', eda.correlations.pearson)}
            {renderCorrMatrix('Spearman Rank Correlation Heatmap', eda.correlations.spearman)}
          </div>
          {renderCorrMatrix(
            "Bias-Corrected Cramér's V (Categorical Association Heatmap)",
            eda.correlations.categorical_cramers_v
          )}

          {/* Numerical Feature Relationships Scatter */}
          {numCols.length >= 2 && (
            <ChartCard
              title="Numerical Feature Relationship (Scatter Plot)"
              subtitle={
                scatterData?.pearson_r !== undefined
                  ? `${scatterX} vs ${scatterY} • Pearson r = ${scatterData.pearson_r}`
                  : 'Select two numerical columns to compare'
              }
              exportName="eda_num_scatter"
              headerRight={
                <div className="flex flex-wrap items-center gap-1.5">
                  <select
                    value={scatterX}
                    onChange={(e) => handleLoadScatterPair(e.target.value, scatterY)}
                    className="px-2 py-1 text-xs border border-[#E5EAF3] rounded-lg bg-white"
                  >
                    {numCols.map((c) => (
                      <option key={c.name} value={c.name}>
                        X: {c.name}
                      </option>
                    ))}
                  </select>
                  <select
                    value={scatterY}
                    onChange={(e) => handleLoadScatterPair(scatterX, e.target.value)}
                    className="px-2 py-1 text-xs border border-[#E5EAF3] rounded-lg bg-white"
                  >
                    {numCols.map((c) => (
                      <option key={c.name} value={c.name}>
                        Y: {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              }
            >
              {scatterData?.points?.length || scatterData?.data?.length ? (
                <div className="w-full h-[290px]">
                  <ResponsiveContainer width="100%" height={290} minWidth={0}>
                    <ScatterChart margin={{ top: 10, right: 16, bottom: 10, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                      <XAxis type="number" dataKey="x" name={scatterX} tick={{ fontSize: 11, fill: '#64748B' }} />
                      <YAxis type="number" dataKey="y" name={scatterY} tick={{ fontSize: 11, fill: '#64748B' }} />
                      <Tooltip cursor={{ strokeDasharray: '3 3' }} contentStyle={TOOLTIP_STYLE} />
                      <Scatter
                        name={`${scatterX} vs ${scatterY}`}
                        data={scatterData.points || scatterData.data}
                        fill="#2563EB"
                        isAnimationActive={false}
                      />
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-[290px] flex items-center justify-center text-xs text-[#64748B]">
                  Select two numerical columns with overlapping non-missing data.
                </div>
              )}
            </ChartCard>
          )}

          {eda.target_relationships?.length > 0 && (
            <Card className="p-5">
              <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">
                Feature-to-Target Statistical Relationships (Non-Causal)
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-[#E5EAF3] text-[#64748B]">
                      <th className="py-2 pr-3">Feature</th>
                      <th className="py-2 px-2">Type</th>
                      <th className="py-2 px-2">Metric</th>
                      <th className="py-2 px-2">Statistic</th>
                      <th className="py-2 px-2">p-value</th>
                      <th className="py-2 pl-2">Sample Size</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E5EAF3] tabular-nums">
                    {eda.target_relationships.map((r: any) => (
                      <tr key={r.feature} className="hover:bg-slate-50">
                        <td className="py-2 pr-3 font-semibold text-[#102A56]">{r.feature}</td>
                        <td className="py-2 px-2">
                          <Badge tone="neutral">{r.feature_type}</Badge>
                        </td>
                        <td className="py-2 px-2">{r.metric}</td>
                        <td className="py-2 px-2 font-semibold text-[#2563EB]">
                          {r.spearman_rho ?? r.eta ?? r.cramers_v ?? '—'}
                        </td>
                        <td className="py-2 px-2">{r.p_value ?? '—'}</td>
                        <td className="py-2 pl-2">{r.sample_size.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </div>
      )}

      {/* TAB 5: INTERACTIVE VISUALIZATION BUILDER */}
      {tab === 'builder' && (
        <div className="space-y-5">
          {eda.recommended_charts?.length > 0 && (
            <Card className="p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#102A56] mb-2.5">
                <Sparkles className="w-3.5 h-3.5 text-[#2563EB]" />
                <span>Recommended Statistically Valid Charts (Click to Generate)</span>
              </div>
              <div className="flex flex-wrap gap-2">
                {eda.recommended_charts.map((rec: any, idx: number) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => {
                      setChartType(rec.chart_type);
                      setXCol(rec.x_column);
                      setYCol(rec.y_column || '');
                      setGroupCol(rec.group_column || '');
                      setAgg(rec.agg || 'mean');
                      customChartMut.mutate({
                        dataset_version: datasetVersion,
                        chart_type: rec.chart_type,
                        x_column: rec.x_column,
                        y_column: rec.y_column || null,
                        group_column: rec.group_column || null,
                        agg: rec.agg || 'mean',
                        date_granularity: dateGranularity,
                        filters,
                      });
                    }}
                    className="px-3 py-1.5 text-xs bg-[#F5F8FF] border border-[#DBEAFE] text-[#102A56] rounded-lg hover:bg-[#EFF6FF] hover:border-[#2563EB] transition-colors text-left"
                  >
                    <span className="font-semibold">{rec.title}</span>{' '}
                    <span className="text-[#64748B]">({rec.chart_type})</span>
                  </button>
                ))}
              </div>
            </Card>
          )}

          <Card className="p-5 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Chart Type</label>
                <select
                  value={chartType}
                  onChange={(e) => setChartType(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  {[
                    { id: 'bar', label: 'Bar Chart' },
                    { id: 'grouped_bar', label: 'Grouped Bar' },
                    { id: 'histogram', label: 'Histogram' },
                    { id: 'boxplot', label: 'Box Plot (Quartiles)' },
                    { id: 'scatter', label: 'Scatter Plot' },
                    { id: 'donut', label: 'Donut Chart' },
                    { id: 'pie', label: 'Pie Chart' },
                    { id: 'line', label: 'Line Chart (Time)' },
                    { id: 'area', label: 'Area Chart (Time)' },
                    { id: 'heatmap', label: 'Cross-Tab Heatmap' },
                  ].map((ct) => (
                    <option key={ct.id} value={ct.id}>
                      {ct.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">X-Axis Column</label>
                <select
                  value={xCol}
                  onChange={(e) => setXCol(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  {allCols.map((c) => (
                    <option key={c.name} value={c.name}>
                      {c.name} ({c.inferred_dtype})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Y-Axis Column (Optional)</label>
                <select
                  value={yCol}
                  onChange={(e) => setYCol(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="">None (Count)</option>
                  {allCols.map((c) => (
                    <option key={c.name} value={c.name}>
                      {c.name} ({c.inferred_dtype})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Group By (Optional)</label>
                <select
                  value={groupCol}
                  onChange={(e) => setGroupCol(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="">No Grouping</option>
                  {allCols
                    .filter((c) => c.inferred_dtype === 'categorical')
                    .map((c) => (
                      <option key={c.name} value={c.name}>
                        {c.name}
                      </option>
                    ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Aggregation</label>
                <select
                  value={agg}
                  onChange={(e) => setAgg(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="mean">Average (Mean)</option>
                  <option value="median">Median</option>
                  <option value="count">Count</option>
                  <option value="sum">Sum</option>
                  <option value="percentage">Percentage (%)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Date Grouping</label>
                <select
                  value={dateGranularity}
                  onChange={(e) => setDateGranularity(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="auto">Auto</option>
                  <option value="day">Daily</option>
                  <option value="week">Weekly</option>
                  <option value="month">Monthly</option>
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                onClick={() =>
                  customChartMut.mutate({
                    dataset_version: datasetVersion,
                    chart_type: chartType,
                    x_column: xCol,
                    y_column: yCol || null,
                    group_column: groupCol || null,
                    agg,
                    date_granularity: dateGranularity,
                    filters,
                  })
                }
                disabled={!xCol || customChartMut.isPending}
              >
                {customChartMut.isPending ? 'Generating...' : 'Generate Chart'}
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  setGroupCol('');
                  setYCol('');
                  setAgg('count');
                  setDateGranularity('auto');
                  customChartMut.reset();
                }}
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Reset Chart
              </Button>
            </div>

            {customChartMut.error && (
              <AlertBanner tone="warning" title="Statistically Incompatible Chart Combination">
                {(customChartMut.error as Error).message}
              </AlertBanner>
            )}
          </Card>

          {chartPayload && (
            <ChartCard
              title={`${chartPayload.chart_type.toUpperCase()}: ${chartPayload.x_column}${
                chartPayload.y_column ? ` vs ${chartPayload.y_column}` : ''
              }${chartPayload.group_column ? ` grouped by ${chartPayload.group_column}` : ''}`}
              subtitle="Use the download button on the top right of this card to export PNG"
              exportName={`builder_${chartPayload.chart_type}`}
            >
              <div className="w-full h-[320px]">{renderBuiltChart(chartPayload)}</div>
            </ChartCard>
          )}
        </div>
      )}
    </div>
  );
};
