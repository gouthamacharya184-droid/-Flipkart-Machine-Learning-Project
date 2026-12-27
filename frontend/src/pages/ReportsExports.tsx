import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Database, Download, FileText, Image as ImageIcon } from 'lucide-react';
import { api, apiUrl } from '../api/client';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  EmptyState,
  SectionHeader,
  StartupSyncCard,
} from '../components/ui/Primitives';

export const ReportsExports: React.FC = () => {
  const { activeDatasetId, activeDetail, datasetVersion, minAgentSamples, defaultStatus, refreshDefaultDataset } =
    useWorkspace();
  const [selectedModelId, setSelectedModelId] = useState<string>('');

  const { data: modelsData } = useQuery({
    queryKey: ['models', activeDatasetId],
    queryFn: () => api.listModels(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
  });

  const { data: reportsData, refetch: refetchReports } = useQuery({
    queryKey: ['reports', activeDatasetId],
    queryFn: () => api.listReports(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
  });

  const genMut = useMutation({
    mutationFn: () =>
      api.generateReport(activeDatasetId!, {
        dataset_version: datasetVersion,
        model_id: selectedModelId || null,
        min_agent_samples: minAgentSamples,
      }),
    onSuccess: () => refetchReports(),
  });

  if (!activeDatasetId || !activeDetail) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={Database}
        title="No Dataset Available for Reports"
        description="Wait for the default Google Drive dataset to sync or manage datasets in Dataset Management."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  const completedModels = (modelsData?.models || []).filter((m) => m.status === 'completed');
  const activeChampion = completedModels.find((m) => m.is_selected) || completedModels[0];
  const chartModelId = selectedModelId || activeChampion?.id || '';

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Reports & Artifact Exports"
        subtitle="Generate 15-section PDF executive reports with embedded Matplotlib/Seaborn charts and formula-safe CSV exports."
      />

      {/* PDF Report Generator */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              Generate Comprehensive PDF Intelligence Report
            </h2>
            <p className="text-xs text-[#64748B] mt-0.5">
              Includes Project Overview, Dataset Quality, EDA, Statistical Findings, CSAT Analysis, Preprocessing, ML Comparison, Confusion Matrix, Feature Importance, Insights, and Recommendations.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {completedModels.length > 0 && (
              <select
                value={selectedModelId}
                onChange={(e) => setSelectedModelId(e.target.value)}
                className="px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
              >
                <option value="">Auto-Select Champion Model</option>
                {completedModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name} (Macro F1: {m.metrics?.f1_macro})
                  </option>
                ))}
              </select>
            )}

            <Button onClick={() => genMut.mutate()} disabled={genMut.isPending}>
              <FileText className="w-4 h-4" />
              {genMut.isPending ? 'Rendering PDF...' : 'Generate PDF Report'}
            </Button>
          </div>
        </div>

        {genMut.error && <AlertBanner tone="critical">{(genMut.error as Error).message}</AlertBanner>}
        {genMut.data && (
          <AlertBanner
            tone="success"
            title="PDF Report Generated Successfully"
            action={
              <a
                href={apiUrl(`/api/reports/download/${genMut.data.report_id}`)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#16A34A] text-white text-xs font-semibold"
              >
                <Download className="w-3.5 h-3.5" />
                Download PDF
              </a>
            }
          >
            Report <b>{genMut.data.filename}</b> created with {genMut.data.sections.length} sections.
          </AlertBanner>
        )}
      </Card>

      {/* Quick CSV & PNG Exports */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card className="p-5 space-y-3">
          <h3 className="text-sm font-display font-bold text-[#102A56]">CSV Data & Metrics Exports</h3>
          <p className="text-xs text-[#64748B]">
            All CSV exports apply spreadsheet formula-injection sanitization.
          </p>
          <div className="flex flex-wrap gap-2.5 pt-1">
            <a
              href={apiUrl(`/api/datasets/${activeDatasetId}/download?version=original`)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#E5EAF3] text-xs font-semibold text-[#102A56] hover:border-[#2563EB]"
            >
              <Download className="w-3.5 h-3.5" />
              Original CSV
            </a>
            <a
              href={apiUrl(`/api/datasets/${activeDatasetId}/download?version=${activeDetail.dataset.has_cleaned_version ? 'cleaned' : 'original'}`)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#E5EAF3] text-xs font-semibold text-[#102A56] hover:border-[#2563EB]"
            >
              <Download className="w-3.5 h-3.5" />
              Cleaned CSV
            </a>
            {completedModels.length > 0 && (
              <a
                href={apiUrl(`/api/reports/${activeDatasetId}/metrics-csv`)}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#E5EAF3] text-xs font-semibold text-[#102A56] hover:border-[#2563EB]"
              >
                <Download className="w-3.5 h-3.5" />
                Model Metrics Comparison CSV
              </a>
            )}
          </div>
        </Card>

        <Card className="p-5 space-y-3">
          <h3 className="text-sm font-display font-bold text-[#102A56]">High-DPI Publication PNG Charts</h3>
          <p className="text-xs text-[#64748B]">
            Download crisp 180-DPI Matplotlib/Seaborn visualizations rendered directly from backend data.
          </p>
          <div className="flex flex-wrap gap-2 pt-1">
            {[
              { key: 'csat_distribution', label: 'CSAT Distribution' },
              { key: 'channel_volume', label: 'Channel Volume' },
              { key: 'category_satisfaction', label: 'Category Satisfaction' },
              ...(chartModelId
                ? [
                    { key: 'confusion_matrix', label: 'Confusion Matrix' },
                    { key: 'feature_importance', label: 'Feature Importance' },
                  ]
                : []),
            ].map((ch) => (
              <a
                key={ch.key}
                href={apiUrl(
                  `/api/reports/${activeDatasetId}/chart-png?chart_key=${ch.key}&version=${datasetVersion}${
                    chartModelId ? `&model_id=${chartModelId}` : ''
                  }`
                )}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#F5F8FF] border border-[#DBEAFE] text-xs font-semibold text-[#102A56] hover:border-[#2563EB]"
              >
                <ImageIcon className="w-3.5 h-3.5 text-[#2563EB]" />
                {ch.label}
              </a>
            ))}
          </div>
        </Card>
      </div>

      {/* Report History */}
      <Card className="p-5">
        <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">Generated Reports History</h3>
        {!reportsData?.reports?.length ? (
          <p className="text-xs text-[#64748B]">No PDF reports generated yet for this dataset.</p>
        ) : (
          <div className="space-y-2">
            {reportsData.reports.map((r: any) => (
              <div
                key={r.id}
                className="p-3 rounded-lg border border-[#E5EAF3] bg-[#F8FAFF] flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <div className="text-xs font-semibold text-[#102A56]">{r.filename}</div>
                  <div className="text-[11px] text-[#64748B]">
                    {r.sections?.length || 15} sections • {new Date(r.created_at).toLocaleString()}
                  </div>
                </div>
                <a
                  href={apiUrl(`/api/reports/download/${r.id}`)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-[#E5EAF3] text-xs font-semibold text-[#2563EB] hover:border-[#2563EB]"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download PDF
                </a>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
