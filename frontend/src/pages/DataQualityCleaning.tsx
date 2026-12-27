import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Database, Download, Eye, RotateCcw, ShieldCheck, Undo2, Wand2 } from 'lucide-react';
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
  StatCard,
} from '../components/ui/Primitives';

const OPERATIONS = [
  { id: 'drop_duplicates', label: 'Remove Duplicate Rows' },
  { id: 'impute_missing', label: 'Impute Missing Values (Mean / Median / Mode)' },
  { id: 'drop_missing_rows', label: 'Drop Rows with Missing Values' },
  { id: 'preserve_missing_indicator', label: 'Preserve Missingness Indicator Columns' },
  { id: 'handle_outliers', label: 'Outlier Handling (IQR / Z-Score)' },
  { id: 'normalize_text', label: 'Normalize & Clean Text Columns' },
  { id: 'parse_dates', label: 'Standardize Date/Time Columns' },
  { id: 'drop_columns', label: 'Drop Unwanted / Constant Columns' },
  { id: 'encode_categorical', label: 'Categorical Encoding (Export Prep)' },
  { id: 'scale_numeric', label: 'Numerical Scaling (Export Prep)' },
  { id: 'log_transform', label: 'Log1p Feature Transformation' },
];

export const DataQualityCleaning: React.FC = () => {
  const { activeDatasetId, activeDetail, refetchDetail, refetchDatasets, defaultStatus, refreshDefaultDataset } =
    useWorkspace();
  const [operation, setOperation] = useState('drop_duplicates');
  const [selectedCols, setSelectedCols] = useState<string[]>([]);
  const [strategy, setStrategy] = useState('median');
  const [fillValue, setFillValue] = useState('Unknown');
  const [outlierMethod, setOutlierMethod] = useState('iqr');
  const [outlierAction, setOutlierAction] = useState('cap');
  const [encodeMethod, setEncodeMethod] = useState('frequency');
  const [scaleMethod, setScaleMethod] = useState('standard');
  const [previewResult, setPreviewResult] = useState<any>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: history, refetch: refetchHistory } = useQuery({
    queryKey: ['cleaning-history', activeDatasetId],
    queryFn: () => api.getCleaningHistory(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
  });

  const buildParams = () => {
    if (operation === 'drop_duplicates') return { subset: selectedCols.length ? selectedCols : null, keep: 'first' };
    if (operation === 'impute_missing') return { columns: selectedCols, strategy, fill_value: fillValue };
    if (operation === 'drop_missing_rows') return { columns: selectedCols, how: 'any' };
    if (operation === 'handle_outliers')
      return { columns: selectedCols, method: outlierMethod, action: outlierAction };
    if (operation === 'normalize_text')
      return { columns: selectedCols, lowercase: true, strip_whitespace: true, remove_special: false };
    if (operation === 'encode_categorical') return { columns: selectedCols, method: encodeMethod };
    if (operation === 'scale_numeric') return { columns: selectedCols, method: scaleMethod };
    return { columns: selectedCols };
  };

  const previewMut = useMutation({
    mutationFn: () => api.previewCleaning(activeDatasetId!, operation, buildParams()),
    onSuccess: (res) => {
      setErrMsg(null);
      setPreviewResult(res);
    },
    onError: (e: any) => setErrMsg(e?.message || 'Preview failed.'),
  });

  const applyMut = useMutation({
    mutationFn: () => api.applyCleaning(activeDatasetId!, operation, buildParams()),
    onSuccess: async () => {
      setErrMsg(null);
      setPreviewResult(null);
      await refetchHistory();
      await refetchDetail();
      await refetchDatasets();
    },
    onError: (e: any) => setErrMsg(e?.message || 'Apply failed.'),
  });

  const undoMut = useMutation({
    mutationFn: () => api.undoCleaning(activeDatasetId!),
    onSuccess: async () => {
      await refetchHistory();
      await refetchDetail();
      await refetchDatasets();
    },
  });

  const resetMut = useMutation({
    mutationFn: () => api.resetCleaning(activeDatasetId!),
    onSuccess: async () => {
      setPreviewResult(null);
      await refetchHistory();
      await refetchDetail();
      await refetchDatasets();
    },
  });

  if (!activeDatasetId || !activeDetail) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={Database}
        title="No Dataset Selected for Cleaning"
        description="Wait for the default Google Drive dataset to sync or manage datasets in Dataset Management."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  const cols = activeDetail.profile.columns;
  const toggleCol = (name: string) =>
    setSelectedCols((prev) => (prev.includes(name) ? prev.filter((c) => c !== name) : [...prev, name]));

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Data Quality & Non-Destructive Cleaning"
        subtitle="Original CSV remains strictly untouched. Preview every transformation before committing and export cleaned datasets safely."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={!history?.steps.length || undoMut.isPending}
              onClick={() => undoMut.mutate()}
            >
              <Undo2 className="w-3.5 h-3.5" />
              Undo Last Step
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={!history?.steps.length || resetMut.isPending}
              onClick={() => resetMut.mutate()}
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reset All
            </Button>
            <a
              href={apiUrl(`/api/datasets/${activeDatasetId}/download?version=${history?.cleaned.exists ? 'cleaned' : 'original'}`)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2563EB] text-white text-xs font-semibold hover:bg-[#1D4ED8]"
            >
              <Download className="w-3.5 h-3.5" />
              Download Cleaned CSV
            </a>
          </div>
        }
      />

      <AlertBanner tone="info" title="Train/Test Leakage Protection Active">
        Every transformation here preserves your original dataset and column mappings. When training ML models in the ML Laboratory, imputation, scaling, and encoding are always re-fitted strictly inside training folds so validation/test records never leak.
      </AlertBanner>

      {errMsg && <AlertBanner tone="critical">{errMsg}</AlertBanner>}

      {/* Original vs Cleaned Comparison */}
      {history && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <StatCard
            label="Original Rows / Cols"
            value={`${history.original.row_count.toLocaleString()} × ${history.original.col_count}`}
            description={`Completeness ${history.original.completeness_pct}% • Quality ${history.original.quality_score}/100`}
          />
          <StatCard
            label="Working Cleaned Rows / Cols"
            value={`${history.cleaned.row_count.toLocaleString()} × ${history.cleaned.col_count}`}
            tone="blue"
            description={`Completeness ${history.cleaned.completeness_pct}% • Quality ${history.cleaned.quality_score}/100`}
          />
          <StatCard
            label="Duplicates Remaining"
            value={history.cleaned.duplicate_row_count.toLocaleString()}
            tone={history.cleaned.duplicate_row_count === 0 ? 'success' : 'warning'}
            description={`Original had ${history.original.duplicate_row_count.toLocaleString()} duplicates`}
          />
          <StatCard
            label="Active Pipeline Steps"
            value={history.steps.length}
            icon={ShieldCheck}
            tone="success"
            description={history.cleaned.exists ? 'Cleaned artifact materialized' : 'Matching original dataset'}
          />
        </div>
      )}

      {/* Transformation Builder */}
      <Card className="p-5 space-y-4">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs font-semibold text-[#64748B] mb-1">Transformation Operation</label>
            <select
              value={operation}
              onChange={(e) => {
                setOperation(e.target.value);
                setPreviewResult(null);
              }}
              className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
            >
              {OPERATIONS.map((op) => (
                <option key={op.id} value={op.id}>
                  {op.label}
                </option>
              ))}
            </select>
          </div>

          {operation === 'impute_missing' && (
            <>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Imputation Strategy</label>
                <select
                  value={strategy}
                  onChange={(e) => setStrategy(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="median">Median (Numerical)</option>
                  <option value="mean">Mean (Numerical)</option>
                  <option value="mode">Mode (Most Frequent)</option>
                  <option value="constant">Constant Value</option>
                </select>
              </div>
              {strategy === 'constant' && (
                <div>
                  <label className="block text-xs font-semibold text-[#64748B] mb-1">Fill Value</label>
                  <input
                    type="text"
                    value={fillValue}
                    onChange={(e) => setFillValue(e.target.value)}
                    className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                  />
                </div>
              )}
            </>
          )}

          {operation === 'handle_outliers' && (
            <>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Detection Method</label>
                <select
                  value={outlierMethod}
                  onChange={(e) => setOutlierMethod(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="iqr">IQR (1.5 × IQR Fences)</option>
                  <option value="zscore">Z-Score (|Z| &gt; 3.0)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#64748B] mb-1">Action</label>
                <select
                  value={outlierAction}
                  onChange={(e) => setOutlierAction(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                >
                  <option value="cap">Winsorize / Cap to Fence</option>
                  <option value="remove">Remove Outlier Rows</option>
                </select>
              </div>
            </>
          )}

          {operation === 'encode_categorical' && (
            <div>
              <label className="block text-xs font-semibold text-[#64748B] mb-1">Encoding Method</label>
              <select
                value={encodeMethod}
                onChange={(e) => setEncodeMethod(e.target.value)}
                className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
              >
                <option value="frequency">Frequency Encoding</option>
                <option value="ordinal">Ordinal Encoding</option>
                <option value="onehot">One-Hot Columns (Top 15)</option>
              </select>
            </div>
          )}

          {operation === 'scale_numeric' && (
            <div>
              <label className="block text-xs font-semibold text-[#64748B] mb-1">Scaling Method</label>
              <select
                value={scaleMethod}
                onChange={(e) => setScaleMethod(e.target.value)}
                className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
              >
                <option value="standard">Standard Scaler (Z-score)</option>
                <option value="minmax">Min-Max [0, 1]</option>
                <option value="robust">Robust (Median/IQR)</option>
              </select>
            </div>
          )}
        </div>

        {/* Column multi-selector */}
        <div>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold text-[#64748B]">
              Target Columns ({selectedCols.length} selected)
            </span>
            <div className="space-x-2 text-xs">
              <button
                type="button"
                onClick={() => setSelectedCols(cols.filter((c) => c.missing_count > 0).map((c) => c.name))}
                className="text-[#2563EB] hover:underline"
              >
                Select Columns with Missing
              </button>
              <button
                type="button"
                onClick={() => setSelectedCols([])}
                className="text-[#64748B] hover:underline"
              >
                Clear
              </button>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto p-2.5 bg-[#F8FAFF] rounded-lg border border-[#E5EAF3]">
            {cols.map((c) => {
              const active = selectedCols.includes(c.name);
              return (
                <button
                  key={c.name}
                  type="button"
                  onClick={() => toggleCol(c.name)}
                  className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                    active
                      ? 'bg-[#2563EB] text-white border-[#2563EB]'
                      : 'bg-white text-[#14213D] border-[#E5EAF3] hover:border-[#2563EB]'
                  }`}
                >
                  {c.name}{' '}
                  <span className={active ? 'text-blue-100' : 'text-[#64748B]'}>
                    ({c.inferred_dtype}{c.missing_count > 0 ? `, ${c.missing_count} NA` : ''})
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap gap-2.5 pt-2">
          <Button variant="outline" onClick={() => previewMut.mutate()} disabled={previewMut.isPending}>
            <Eye className="w-4 h-4" />
            {previewMut.isPending ? 'Simulating...' : 'Preview Before & After'}
          </Button>
          <Button onClick={() => applyMut.mutate()} disabled={applyMut.isPending}>
            <Wand2 className="w-4 h-4" />
            {applyMut.isPending ? 'Applying...' : 'Apply Step to Cleaned Version'}
          </Button>
        </div>
      </Card>

      {/* Preview Diff Panel */}
      {previewResult && (
        <Card className="p-5 border-[#BFDBFE] bg-[#F8FAFF] space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-display font-bold text-[#102A56]">Transformation Preview</h3>
            <Badge tone={previewResult.preview.leakage_safe_for_ml ? 'success' : 'warning'}>
              {previewResult.preview.leakage_safe_for_ml ? 'Row-Level / Leakage-Safe' : 'Export Prep Only (Re-fit in ML CV)'}
            </Badge>
          </div>
          {previewResult.leakage_warning && (
            <AlertBanner tone="warning">{previewResult.leakage_warning}</AlertBanner>
          )}
          <div className="grid grid-cols-3 gap-3 text-xs">
            <Card className="p-3">
              <div className="text-[#64748B]">Rows</div>
              <div className="font-bold text-[#102A56] tabular-nums mt-0.5">
                {previewResult.preview.rows_before} → {previewResult.preview.rows_after} ({previewResult.preview.rows_delta >= 0 ? '+' : ''}
                {previewResult.preview.rows_delta})
              </div>
            </Card>
            <Card className="p-3">
              <div className="text-[#64748B]">Columns</div>
              <div className="font-bold text-[#102A56] tabular-nums mt-0.5">
                {previewResult.preview.cols_before} → {previewResult.preview.cols_after}
              </div>
            </Card>
            <Card className="p-3">
              <div className="text-[#64748B]">Missing Cells</div>
              <div className="font-bold text-[#102A56] tabular-nums mt-0.5">
                {previewResult.preview.missing_before} → {previewResult.preview.missing_after}
              </div>
            </Card>
          </div>
          <ul className="list-disc pl-5 text-xs text-[#14213D] space-y-1">
            {previewResult.preview.details.map((d: string, idx: number) => (
              <li key={idx}>{d}</li>
            ))}
          </ul>
        </Card>
      )}

      {/* Recorded Pipeline History */}
      <Card className="p-5">
        <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">Preprocessing Audit Log</h3>
        {!history?.steps.length ? (
          <p className="text-xs text-[#64748B]">No preprocessing steps recorded yet. Original dataset is active.</p>
        ) : (
          <div className="space-y-2.5">
            {history.steps.map((s) => (
              <div
                key={s.id}
                className="p-3 rounded-lg border border-[#E5EAF3] bg-[#F8FAFF] flex flex-col sm:flex-row sm:items-center justify-between gap-2"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone="navy">Step {s.step_order}</Badge>
                    <span className="text-xs font-bold text-[#102A56]">{s.operation}</span>
                    <Badge tone={s.leakage_safe_for_ml ? 'success' : 'warning'}>
                      {s.leakage_safe_for_ml ? 'Leakage-Safe' : 'Export-Only Stat Transform'}
                    </Badge>
                  </div>
                  <div className="text-xs text-[#64748B] mt-1">
                    {s.summary.details.join(' ')}
                  </div>
                </div>
                <div className="text-[11px] text-[#64748B] tabular-nums">
                  Rows: {s.summary.rows_before} → {s.summary.rows_after} | NA: {s.summary.missing_before} →{' '}
                  {s.summary.missing_after}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
