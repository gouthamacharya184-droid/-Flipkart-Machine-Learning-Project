import React, { useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  CheckCircle2,
  Cloud,
  Database,
  Download,
  Eye,
  EyeOff,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { api, apiUrl, uploadCsvWithProgress } from '../api/client';
import { ColumnMappingItem } from '../api/types';
import { useWorkspace } from '../context/WorkspaceContext';
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  EmptyState,
  SectionHeader,
  StatCard,
} from '../components/ui/Primitives';

const SEMANTIC_ROLES = [
  'unmapped',
  'target_csat',
  'channel',
  'category',
  'sub_category',
  'customer_remarks',
  'order_timestamp',
  'issue_reported_at',
  'issue_responded_at',
  'response_status',
  'survey_response_date',
  'customer_city',
  'product_category',
  'item_price',
  'handling_time',
  'agent_name',
  'supervisor',
  'manager',
  'tenure_bucket',
  'agent_shift',
  'interaction_id',
  'order_id',
  'customer_id',
  'resolution_status',
];

export const DatasetManagement: React.FC = () => {
  const {
    datasets,
    refetchDatasets,
    activeDatasetId,
    setActiveDatasetId,
    activeDetail,
    refetchDetail,
    datasetVersion,
    defaultStatus,
    refreshDefaultDataset,
    restoreDefaultDataset,
    isSyncingDefault,
  } = useWorkspace();

  const fileInputRef = useRef<HTMLInputElement>(null);
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const [replaceTargetId, setReplaceTargetId] = useState<string | null>(null);
  const [customName, setCustomName] = useState('');
  const [dragOver, setDragOver] = useState(false);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  const [draftMappings, setDraftMappings] = useState<ColumnMappingItem[] | null>(null);
  const [previewPage, setPreviewPage] = useState(1);
  const [maskPii, setMaskPii] = useState(true);

  const { data: previewData, isLoading: loadingPreview } = useQuery({
    queryKey: ['dataset-preview', activeDatasetId, previewPage, datasetVersion, maskPii],
    queryFn: () => api.previewDataset(activeDatasetId!, previewPage, 20, datasetVersion, maskPii),
    enabled: Boolean(activeDatasetId),
  });

  const handleUploadFile = async (file: File, replaceId?: string | null) => {
    setUploadError(null);
    setUploadSuccess(null);
    setUploadPct(5);
    try {
      const endpoint = replaceId ? `/api/datasets/${replaceId}/replace` : '/api/datasets/upload';
      const res = await uploadCsvWithProgress(endpoint, file, customName, (p) => setUploadPct(p));
      setUploadPct(null);
      setCustomName('');
      setDraftMappings(null);
      setPreviewPage(1);
      await refetchDatasets();
      setActiveDatasetId(res.dataset.id, true);
      await refetchDetail();
      setUploadSuccess(
        `Processed '${res.dataset.original_filename}' (${res.dataset.row_count.toLocaleString()} rows, ${res.dataset.col_count} columns, encoding: ${res.dataset.encoding}).`
      );
    } catch (err: any) {
      setUploadPct(null);
      setUploadError(err?.message || 'Upload failed.');
    }
  };

  const saveMappingsMut = useMutation({
    mutationFn: (mappings: ColumnMappingItem[]) => api.updateMappings(activeDatasetId!, mappings),
    onSuccess: async () => {
      setDraftMappings(null);
      await refetchDetail();
      setUploadSuccess('Column semantic mappings updated and confirmed.');
    },
    onError: (err: any) => setUploadError(err?.message || 'Failed to save mappings.'),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => api.deleteDataset(id),
    onSuccess: async (_, deletedId) => {
      if (activeDatasetId === deletedId) setActiveDatasetId(null);
      await refetchDatasets();
    },
  });

  const currentMappings = draftMappings ?? activeDetail?.mappings ?? [];
  const targetMapped = currentMappings.find((m) => m.semantic_role === 'target_csat');

  const updateLocalMapping = (colName: string, patch: Partial<ColumnMappingItem>) => {
    const base = [...currentMappings];
    const idx = base.findIndex((m) => m.column_name === colName);
    if (idx >= 0) {
      base[idx] = { ...base[idx], ...patch };
      setDraftMappings(base);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Dataset Management & Intelligence Engine"
        subtitle="Upload any customer service CSV to automatically detect encoding, delimiters, data quality issues, PII, and semantic column roles."
        actions={
          activeDetail && (
            <a
              href={apiUrl(`/api/datasets/${activeDetail.dataset.id}/download?version=original`)}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-white border border-[#E5EAF3] text-xs font-semibold text-[#102A56] hover:border-[#2563EB] hover:text-[#2563EB]"
            >
              <Download className="w-3.5 h-3.5" />
              Download Original CSV
            </a>
          )
        }
      />

      {uploadError && (
        <AlertBanner tone="critical" title="Upload / Processing Error">
          {uploadError}
        </AlertBanner>
      )}
      {uploadSuccess && (
        <AlertBanner tone="success" title="Dataset Ready">
          {uploadSuccess}
        </AlertBanner>
      )}

      {/* Default Google Drive Source & Persistent Cache Panel */}
      <Card className="p-5">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Cloud className="w-4 h-4 text-[#2563EB]" />
              <h2 className="text-sm font-display font-bold text-[#102A56]">
                Default Google Drive Source & Cache
              </h2>
              <Badge
                tone={
                  defaultStatus?.cache_status === 'fresh' || defaultStatus?.cache_status === 'cached'
                    ? 'success'
                    : defaultStatus?.stale
                    ? 'warning'
                    : defaultStatus?.status === 'error'
                    ? 'critical'
                    : 'blue'
                }
              >
                {defaultStatus?.cache_status || 'initializing'}
              </Badge>
              {defaultStatus?.stale && <Badge tone="warning">Stale Fallback</Badge>}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-x-6 gap-y-1 text-xs text-[#64748B] pt-1">
              <div>
                <span className="font-semibold text-[#102A56]">File ID:</span>{' '}
                <span className="font-mono text-[11px]">{defaultStatus?.file_id || '—'}</span>
              </div>
              <div>
                <span className="font-semibold text-[#102A56]">Filename:</span>{' '}
                {defaultStatus?.filename || 'Customer_support_data.csv'}
              </div>
              <div>
                <span className="font-semibold text-[#102A56]">Dataset ID:</span>{' '}
                <span className="font-mono text-[11px]">
                  {defaultStatus?.dataset_id ? defaultStatus.dataset_id.slice(0, 13) + '…' : '—'}
                </span>
              </div>
              <div>
                <span className="font-semibold text-[#102A56]">Dimensions:</span>{' '}
                {defaultStatus?.row_count != null
                  ? `${defaultStatus.row_count.toLocaleString()} × ${defaultStatus.col_count}`
                  : '—'}
              </div>
              <div>
                <span className="font-semibold text-[#102A56]">Last Sync:</span>{' '}
                {defaultStatus?.last_synced_at
                  ? new Date(defaultStatus.last_synced_at).toLocaleString()
                  : 'Pending'}
              </div>
              <div className="sm:col-span-2 lg:col-span-3 truncate" title={defaultStatus?.checksum_sha256 || ''}>
                <span className="font-semibold text-[#102A56]">SHA-256:</span>{' '}
                <span className="font-mono text-[11px]">
                  {defaultStatus?.checksum_sha256 || 'Not yet computed'}
                </span>
              </div>
            </div>
            {defaultStatus?.error && (
              <div className="text-xs text-[#DC2626] mt-1">Last sync notice: {defaultStatus.error}</div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              size="sm"
              variant="outline"
              disabled={isSyncingDefault}
              onClick={() => refreshDefaultDataset()}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isSyncingDefault ? 'animate-spin' : ''}`} />
              Refresh Dataset
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={isSyncingDefault}
              onClick={() => restoreDefaultDataset()}
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Restore Default Dataset
            </Button>
          </div>
        </div>
      </Card>

      {/* Upload Dropzone */}
      <Card className="p-6">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const f = e.dataTransfer.files?.[0];
            if (f) handleUploadFile(f);
          }}
          className={`border-2 border-dashed rounded-xl p-8 text-center transition-colors ${
            dragOver ? 'border-[#2563EB] bg-[#EFF6FF]' : 'border-[#CBD5E1] bg-[#F8FAFF]'
          }`}
        >
          <div className="w-12 h-12 rounded-2xl bg-[#EFF6FF] text-[#2563EB] flex items-center justify-center mx-auto mb-3">
            <UploadCloud className="w-6 h-6" />
          </div>
          <h3 className="text-base font-display font-bold text-[#102A56]">
            Drag and drop your Flipkart Customer Service CSV
          </h3>
          <p className="text-xs text-[#64748B] mt-1">
            Automatic encoding detection, delimiter sniffing, schema profiling, and PII scanning (Max 150 MB).
          </p>

          <div className="mt-4 flex flex-col sm:flex-row items-center justify-center gap-2.5 max-w-md mx-auto">
            <input
              type="text"
              placeholder="Optional dataset label..."
              value={customName}
              onChange={(e) => setCustomName(e.target.value)}
              className="w-full sm:flex-1 px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
            />
            <Button onClick={() => fileInputRef.current?.click()} disabled={uploadPct !== null}>
              Browse CSV File
            </Button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) handleUploadFile(f);
                e.target.value = '';
              }}
            />
            <input
              ref={replaceInputRef}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f && replaceTargetId) handleUploadFile(f, replaceTargetId);
                setReplaceTargetId(null);
                e.target.value = '';
              }}
            />
          </div>

          {uploadPct !== null && (
            <div className="mt-5 max-w-md mx-auto">
              <div className="flex justify-between text-xs text-[#102A56] font-medium mb-1">
                <span>Uploading & profiling CSV...</span>
                <span className="tabular-nums">{uploadPct}%</span>
              </div>
              <div className="h-2 bg-[#E5EAF3] rounded-full overflow-hidden">
                <div
                  className="h-full bg-[#2563EB] transition-all duration-150"
                  style={{ width: `${uploadPct}%` }}
                />
              </div>
            </div>
          )}
        </div>
      </Card>

      {/* Upload History */}
      {datasets.length > 0 && (
        <Card className="p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-display font-bold text-[#102A56]">Uploaded Datasets History</h2>
            <span className="text-xs text-[#64748B]">{datasets.length} stored</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-[#E5EAF3] text-[#64748B]">
                  <th className="py-2 pr-3 font-semibold">Dataset</th>
                  <th className="py-2 px-3 font-semibold">Rows × Cols</th>
                  <th className="py-2 px-3 font-semibold">Encoding / Delim</th>
                  <th className="py-2 px-3 font-semibold">Size</th>
                  <th className="py-2 pl-3 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5EAF3]">
                {datasets.map((d) => {
                  const isActive = d.id === activeDatasetId;
                  return (
                    <tr key={d.id} className={isActive ? 'bg-[#F5F8FF]' : 'hover:bg-slate-50'}>
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-[#102A56] flex items-center gap-2">
                          {d.name}
                          {isActive && <Badge tone="blue">Active</Badge>}
                          {d.has_cleaned_version && <Badge tone="success">Cleaned</Badge>}
                        </div>
                        <div className="text-[11px] text-[#64748B]">{d.original_filename}</div>
                      </td>
                      <td className="py-2.5 px-3 tabular-nums">
                        {d.row_count.toLocaleString()} × {d.col_count}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-[11px]">
                        {d.encoding} / '{d.delimiter === '\t' ? '\\t' : d.delimiter}'
                      </td>
                      <td className="py-2.5 px-3 tabular-nums">
                        {(d.file_size_bytes / 1024).toFixed(1)} KB
                      </td>
                      <td className="py-2.5 pl-3 text-right space-x-1.5 whitespace-nowrap">
                        {!isActive && (
                          <Button size="sm" variant="outline" onClick={() => setActiveDatasetId(d.id)}>
                            Select
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="ghost"
                          title="Replace dataset CSV"
                          onClick={() => {
                            setReplaceTargetId(d.id);
                            replaceInputRef.current?.click();
                          }}
                        >
                          <RefreshCw className="w-3.5 h-3.5" />
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          title="Delete dataset"
                          onClick={() => deleteMut.mutate(d.id)}
                        >
                          <Trash2 className="w-3.5 h-3.5 text-[#DC2626]" />
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {!activeDetail ? (
        <EmptyState
          icon={Database}
          title="No Dataset Selected"
          description="Upload a CSV file above to inspect automatic column types, data quality diagnostics, and semantic mappings."
        />
      ) : (
        <>
          {/* Profiling Summary Metrics */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            <StatCard
              label="Rows"
              value={activeDetail.profile.row_count.toLocaleString()}
              description={`${activeDetail.profile.duplicate_row_count.toLocaleString()} duplicate rows (${activeDetail.profile.duplicate_row_pct}%)`}
            />
            <StatCard
              label="Columns"
              value={activeDetail.profile.col_count}
              description={`${activeDetail.profile.type_groups.numerical?.length || 0} num • ${activeDetail.profile.type_groups.categorical?.length || 0} cat • ${activeDetail.profile.type_groups.datetime?.length || 0} date`}
            />
            <StatCard
              label="Completeness"
              value={`${activeDetail.profile.completeness_pct}%`}
              tone={activeDetail.profile.completeness_pct >= 90 ? 'success' : 'warning'}
              description={`${activeDetail.profile.total_missing_cells.toLocaleString()} missing cells`}
            />
            <StatCard
              label="Quality Score"
              value={`${activeDetail.profile.quality_score}/100`}
              tone={activeDetail.profile.quality_score >= 80 ? 'success' : 'warning'}
              description={`${activeDetail.profile.total_outliers_iqr.toLocaleString()} IQR outliers detected`}
            />
            <StatCard
              label="PII & Constants"
              value={`${activeDetail.profile.pii_columns.length} / ${activeDetail.profile.constant_columns.length}`}
              tone={activeDetail.profile.pii_columns.length > 0 ? 'warning' : 'neutral'}
              description="Sensitive PII cols / Constant cols"
            />
          </div>

          {/* Target Mapping Confirmation Alert */}
          {!targetMapped ? (
            <AlertBanner tone="warning" title="Target Variable Not Automatically Assigned">
              No column matched a satisfaction target with high certainty. Review{' '}
              {activeDetail.target_candidates.length > 0
                ? `candidates (${activeDetail.target_candidates.map((c) => `${c.column_name} [${c.confidence}]`).join(', ')})`
                : 'all columns'}{' '}
              in the Semantic Mapping table below and assign <b>target_csat</b> before training ML models.
            </AlertBanner>
          ) : !targetMapped.confirmed ? (
            <AlertBanner
              tone="info"
              title={`Suggested Target Detected: ${targetMapped.column_name}`}
              action={
                <Button
                  size="sm"
                  onClick={() => {
                    const updated = currentMappings.map((m) =>
                      m.column_name === targetMapped.column_name ? { ...m, confirmed: true } : m
                    );
                    saveMappingsMut.mutate(updated);
                  }}
                >
                  Confirm Target Mapping
                </Button>
              }
            >
              Suggested as <b>target_csat</b> ({targetMapped.confidence} confidence — {targetMapped.rationale}). Please confirm before ML training.
            </AlertBanner>
          ) : null}

          {/* Semantic Mapping & Column Profile Table */}
          <Card className="p-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
              <div>
                <h2 className="text-sm font-display font-bold text-[#102A56]">
                  Column Profiling & Semantic Role Mapping
                </h2>
                <p className="text-xs text-[#64748B]">
                  Verify inferred types and override semantic roles where necessary.
                </p>
              </div>
              <Button
                size="sm"
                disabled={saveMappingsMut.isPending}
                onClick={() => saveMappingsMut.mutate(currentMappings)}
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                {saveMappingsMut.isPending ? 'Saving...' : 'Save & Confirm Mappings'}
              </Button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-[#E5EAF3] text-[#64748B]">
                    <th className="py-2 pr-3 font-semibold">Column</th>
                    <th className="py-2 px-2 font-semibold">Inferred Type</th>
                    <th className="py-2 px-2 font-semibold">Missing</th>
                    <th className="py-2 px-2 font-semibold">Unique</th>
                    <th className="py-2 px-2 font-semibold">Quality Flags</th>
                    <th className="py-2 px-2 font-semibold">Semantic Role</th>
                    <th className="py-2 pl-2 font-semibold text-center">Confirmed</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E5EAF3]">
                  {activeDetail.profile.columns.map((col) => {
                    const mapping = currentMappings.find((m) => m.column_name === col.name);
                    return (
                      <tr key={col.name} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3">
                          <div className="font-semibold text-[#102A56]">{col.name}</div>
                          <div className="text-[11px] text-[#64748B] truncate max-w-[180px]">
                            e.g. {col.sample_values.slice(0, 2).join(', ') || '—'}
                          </div>
                        </td>
                        <td className="py-2.5 px-2">
                          <Badge tone="neutral">{col.inferred_dtype}</Badge>
                        </td>
                        <td className="py-2.5 px-2 tabular-nums">
                          {col.missing_count.toLocaleString()} ({col.missing_pct}%)
                        </td>
                        <td className="py-2.5 px-2 tabular-nums">{col.unique_count.toLocaleString()}</td>
                        <td className="py-2.5 px-2 space-x-1">
                          {col.is_constant && <Badge tone="warning">Constant</Badge>}
                          {col.sensitive_pii && (
                            <Badge tone="critical">
                              <ShieldAlert className="w-3 h-3" /> PII
                            </Badge>
                          )}
                          {col.outlier_iqr_count > 0 && (
                            <Badge tone="warning">{col.outlier_iqr_count} outliers</Badge>
                          )}
                          {col.invalid_values_count > 0 && (
                            <Badge tone="critical">{col.invalid_values_count} invalid</Badge>
                          )}
                        </td>
                        <td className="py-2.5 px-2">
                          <select
                            value={mapping?.semantic_role || 'unmapped'}
                            onChange={(e) =>
                              updateLocalMapping(col.name, {
                                semantic_role: e.target.value,
                                confirmed: true,
                                confidence: 'manual',
                              })
                            }
                            className="px-2 py-1 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                          >
                            {SEMANTIC_ROLES.map((r) => (
                              <option key={r} value={r}>
                                {r}
                              </option>
                            ))}
                          </select>
                          {mapping && mapping.semantic_role !== 'unmapped' && (
                            <div className="text-[10px] text-[#64748B] mt-0.5 max-w-[210px] truncate">
                              {mapping.confidence}: {mapping.rationale}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 pl-2 text-center">
                          <input
                            type="checkbox"
                            checked={Boolean(mapping?.confirmed)}
                            onChange={(e) =>
                              updateLocalMapping(col.name, { confirmed: e.target.checked })
                            }
                            className="h-4 w-4 accent-[#2563EB] rounded"
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Dataset Preview Table */}
          <Card className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h2 className="text-sm font-display font-bold text-[#102A56]">
                  Dataset Preview ({datasetVersion})
                </h2>
                <p className="text-xs text-[#64748B]">
                  Page {previewData?.page || 1} of {previewData?.total_pages || 1} (
                  {previewData?.total_rows?.toLocaleString() || 0} rows)
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" onClick={() => setMaskPii((m) => !m)}>
                  {maskPii ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                  {maskPii ? 'PII Masked' : 'PII Visible'}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={previewPage <= 1}
                  onClick={() => setPreviewPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!previewData || previewPage >= previewData.total_pages}
                  onClick={() => setPreviewPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>

            {loadingPreview ? (
              <div className="py-10 text-center text-xs text-[#64748B]">Loading preview rows...</div>
            ) : (
              <div className="overflow-x-auto border border-[#E5EAF3] rounded-lg">
                <table className="w-full text-xs text-left">
                  <thead className="bg-[#F8FAFF] border-b border-[#E5EAF3]">
                    <tr>
                      {(previewData?.columns || []).map((c: string) => (
                        <th key={c} className="px-3 py-2 font-semibold text-[#102A56] whitespace-nowrap">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E5EAF3]">
                    {(previewData?.rows || []).map((row: any, idx: number) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        {(previewData?.columns || []).map((c: string) => (
                          <td key={c} className="px-3 py-2 text-[#14213D] max-w-[220px] truncate">
                            {row[c] === null || row[c] === undefined ? (
                              <span className="text-slate-400 italic">null</span>
                            ) : (
                              String(row[c])
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
};
