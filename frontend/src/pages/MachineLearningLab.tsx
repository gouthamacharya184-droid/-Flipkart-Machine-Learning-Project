import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Award,
  CheckCircle2,
  Database,
  FlaskConical,
  Info,
  Play,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import { MLModelRun } from '../api/types';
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

const ALGOS = [
  { id: 'logistic_regression', label: 'Logistic Regression' },
  { id: 'decision_tree', label: 'Decision Tree' },
  { id: 'random_forest', label: 'Random Forest' },
  { id: 'gradient_boosting', label: 'Gradient Boosting' },
  { id: 'xgboost', label: 'XGBoost' },
  { id: 'svm', label: 'Support Vector Machine (SVM)' },
];

export const MachineLearningLab: React.FC = () => {
  const { activeDatasetId, activeDetail, datasetVersion, setActiveModelId, defaultStatus, refreshDefaultDataset } =
    useWorkspace();

  const [targetCol, setTargetCol] = useState('');
  const [targetConfirmed, setTargetConfirmed] = useState(false);
  const [mappingMode, setMappingMode] = useState<'direct' | 'binned'>('direct');
  const [bins, setBins] = useState<{ label: string; min: number; max: number; include_min: boolean; include_max: boolean }[]>([]);
  const [selectedFeatures, setSelectedFeatures] = useState<string[]>([]);
  const [selectedAlgos, setSelectedAlgos] = useState<string[]>(['logistic_regression', 'random_forest']);
  const [testSize, setTestSize] = useState(0.2);
  const [seed, setSeed] = useState(42);
  const [cvFolds, setCvFolds] = useState(5);
  const [classBalance, setClassBalance] = useState<'balanced' | 'none'>('balanced');
  const [splitStrategy, setSplitStrategy] = useState<'stratified' | 'time' | 'group'>('stratified');
  const [splitColumn, setSplitColumn] = useState('');
  const [deduplicateSplit, setDeduplicateSplit] = useState(true);
  const [tuning, setTuning] = useState(false);
  const [allowText, setAllowText] = useState(false);
  const [excludeLeakage, setExcludeLeakage] = useState(true);
  const [trainError, setTrainError] = useState<string | null>(null);
  const [inspectedModelId, setInspectedModelId] = useState<string | null>(null);

  // Suggest target only if already mapped as target_csat; never auto-confirm
  useEffect(() => {
    if (!activeDetail) return;
    const mapped = activeDetail.mappings.find((m) => m.semantic_role === 'target_csat');
    if (mapped && !targetCol) {
      setTargetCol(mapped.column_name);
      setTargetConfirmed(false);
    } else if (!targetCol && activeDetail.profile.columns.length) {
      setTargetCol(activeDetail.profile.columns[0].name);
      setTargetConfirmed(false);
    }
  }, [activeDetail, targetCol]);

  const { data: targetInfo } = useQuery({
    queryKey: ['inspect-target', activeDatasetId, targetCol, datasetVersion],
    queryFn: () => api.inspectTarget(activeDatasetId!, targetCol, datasetVersion),
    enabled: Boolean(activeDatasetId && targetCol),
  });

  useEffect(() => {
    if (!targetInfo) return;
    setMappingMode(targetInfo.recommended_mode || 'direct');
    setBins(targetInfo.suggested_bins || []);
  }, [targetInfo]);

  const { data: leakageScan } = useQuery({
    queryKey: ['leakage-scan', activeDatasetId, targetCol, datasetVersion],
    queryFn: () => api.scanLeakage(activeDatasetId!, targetCol, datasetVersion),
    enabled: Boolean(activeDatasetId && targetCol),
  });

  useEffect(() => {
    if (!leakageScan) return;
    const defaults = leakageScan.features
      .filter((f: any) => f.default_include)
      .map((f: any) => f.column_name);
    setSelectedFeatures(defaults);
  }, [leakageScan]);

  const { data: modelsData, refetch: refetchModels } = useQuery({
    queryKey: ['models', activeDatasetId],
    queryFn: () => api.listModels(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
    refetchInterval: (query) => {
      const models = query.state.data?.models || [];
      return models.some((m) => m.status === 'queued' || m.status === 'running') ? 1200 : false;
    },
  });

  const models: MLModelRun[] = modelsData?.models || [];
  const completedModels = models.filter((m) => m.status === 'completed');

  useEffect(() => {
    if (completedModels.length > 0 && !inspectedModelId) {
      const champ = completedModels.find((m) => m.is_selected) || completedModels[0];
      setInspectedModelId(champ.id);
      setActiveModelId(champ.id);
    }
  }, [completedModels, inspectedModelId, setActiveModelId]);

  const trainMut = useMutation({
    mutationFn: () =>
      api.trainModels(
        {
          dataset_id: activeDatasetId,
          dataset_version: datasetVersion,
          target_column: targetCol,
          target_confirmed: targetConfirmed,
          target_mapping: {
            mode: mappingMode,
            bins: mappingMode === 'binned' ? bins : null,
          },
          feature_columns: selectedFeatures,
          algorithms: selectedAlgos,
          test_size: testSize,
          random_seed: seed,
          cv_folds: cvFolds,
          class_balance: classBalance,
          split_strategy: splitStrategy,
          split_column: splitStrategy !== 'stratified' ? splitColumn || null : null,
          deduplicate_split: deduplicateSplit,
          hyperparameter_tuning: tuning,
          allow_text_features: allowText,
          exclude_leakage_columns: excludeLeakage,
        },
        true
      ),
    onSuccess: async () => {
      setTrainError(null);
      await refetchModels();
    },
    onError: (e: any) => setTrainError(e?.message || 'Training launch failed.'),
  });

  const selectMut = useMutation({
    mutationFn: (modelId: string) => api.selectChampionModel(modelId),
    onSuccess: async (m) => {
      setActiveModelId(m.id);
      await refetchModels();
    },
  });

  const deleteMut = useMutation({
    mutationFn: (modelId: string) => api.deleteModel(modelId),
    onSuccess: async () => {
      setInspectedModelId(null);
      await refetchModels();
    },
  });

  if (!activeDatasetId || !activeDetail) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={Database}
        title="No Dataset Available for ML Laboratory"
        description="Wait for the default Google Drive dataset to sync or manage datasets in Dataset Management."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  const inspectedModel = completedModels.find((m) => m.id === inspectedModelId) || completedModels[0];
  const toggleItem = (arr: string[], val: string, setter: (v: string[]) => void) =>
    setter(arr.includes(val) ? arr.filter((x) => x !== val) : [...arr, val]);

  const comparisonChartData = completedModels.map((m) => ({
    name: m.display_name,
    Accuracy: m.metrics?.accuracy || 0,
    'Macro F1': m.metrics?.f1_macro || 0,
    'Weighted F1': m.metrics?.f1_weighted || 0,
  }));

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Machine Learning Laboratory"
        subtitle="Leakage-safe Scikit-learn training pipelines, held-out cross-validation, multi-model comparison, and feature explainability."
      />

      {/* Step 1: Target Variable & Scale Inspection */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              1. Inspect Target Distribution & Confirm Label Mapping
            </h2>
            <p className="text-xs text-[#64748B]">
              CSAT scales are never assumed. Inspect observed values and explicitly confirm classification classes before training.
            </p>
          </div>
          <select
            value={targetCol}
            onChange={(e) => {
              setTargetCol(e.target.value);
              setTargetConfirmed(false);
            }}
            className="px-3 py-2 text-xs font-semibold bg-white border border-[#E5EAF3] rounded-lg"
          >
            {activeDetail.profile.columns.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name} ({c.inferred_dtype})
              </option>
            ))}
          </select>
        </div>

        {targetInfo && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 pt-2">
            <div>
              <div className="flex flex-wrap gap-2 mb-3 text-xs">
                <Badge tone="blue">{targetInfo.valid_count.toLocaleString()} valid rows</Badge>
                <Badge tone={targetInfo.missing_count > 0 ? 'warning' : 'success'}>
                  {targetInfo.missing_count} missing
                </Badge>
                <Badge tone="neutral">{targetInfo.unique_count} unique values</Badge>
                {targetInfo.is_imbalanced && (
                  <Badge tone="warning">Imbalance ratio {targetInfo.imbalance_ratio}x</Badge>
                )}
              </div>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={targetInfo.distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                    <XAxis dataKey="value" tick={{ fontSize: 11, fill: '#64748B' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748B' }} />
                    <Tooltip />
                    <Bar dataKey="count" fill="#2563EB" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant={mappingMode === 'direct' ? 'primary' : 'outline'}
                  onClick={() => setMappingMode('direct')}
                >
                  Direct Observed Classes
                </Button>
                {targetInfo.is_numeric && (
                  <Button
                    size="sm"
                    variant={mappingMode === 'binned' ? 'primary' : 'outline'}
                    onClick={() => setMappingMode('binned')}
                  >
                    Custom Binned Classes (Low/Med/High)
                  </Button>
                )}
              </div>

              {mappingMode === 'direct' ? (
                <div className="p-3 rounded-lg bg-[#F8FAFF] border border-[#E5EAF3] text-xs text-[#14213D]">
                  Model will predict observed discrete values directly:{' '}
                  <b>{targetInfo.distribution.map((d: any) => d.value).join(', ')}</b>
                </div>
              ) : (
                <div className="space-y-2">
                  {bins.map((b, idx) => (
                    <div key={idx} className="grid grid-cols-4 gap-2 items-center text-xs">
                      <input
                        type="text"
                        value={b.label}
                        onChange={(e) => {
                          const next = [...bins];
                          next[idx] = { ...b, label: e.target.value };
                          setBins(next);
                        }}
                        className="px-2 py-1.5 border border-[#E5EAF3] rounded-lg font-semibold"
                      />
                      <input
                        type="number"
                        step="any"
                        value={b.min}
                        onChange={(e) => {
                          const next = [...bins];
                          next[idx] = { ...b, min: Number(e.target.value) };
                          setBins(next);
                        }}
                        className="px-2 py-1.5 border border-[#E5EAF3] rounded-lg tabular-nums"
                      />
                      <input
                        type="number"
                        step="any"
                        value={b.max}
                        onChange={(e) => {
                          const next = [...bins];
                          next[idx] = { ...b, max: Number(e.target.value) };
                          setBins(next);
                        }}
                        className="px-2 py-1.5 border border-[#E5EAF3] rounded-lg tabular-nums"
                      />
                      <span className="text-[11px] text-[#64748B]">
                        {b.include_min ? '[' : '('}
                        {b.min}, {b.max}
                        {b.include_max ? ']' : ')'}
                      </span>
                    </div>
                  ))}
                </div>
              )}

              <label className="flex items-start gap-2.5 p-3 rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] cursor-pointer text-xs text-[#102A56]">
                <input
                  type="checkbox"
                  checked={targetConfirmed}
                  onChange={(e) => setTargetConfirmed(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-[#2563EB]"
                />
                <span>
                  <b>Confirm Target & Class Mapping:</b> I have inspected the observed distribution of{' '}
                  <b>{targetCol}</b> and confirm the class labels above.
                </span>
              </label>
            </div>
          </div>
        )}
      </Card>

      {/* Step 2: Leakage Guard & Feature Selection */}
      <Card className="p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              2. Leakage Safeguards & Input Feature Selection
            </h2>
            <p className="text-xs text-[#64748B]">
              Identifiers, post-outcome survey columns, and unopted free-text remarks are flagged automatically.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={excludeLeakage}
                onChange={(e) => setExcludeLeakage(e.target.checked)}
                className="accent-[#2563EB]"
              />
              Enforce Leakage Exclusions
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={allowText}
                onChange={(e) => setAllowText(e.target.checked)}
                className="accent-[#2563EB]"
              />
              Allow Text TF-IDF Features
            </label>
          </div>
        </div>

        {leakageScan?.duplicate_warning && (
          <AlertBanner tone="warning">{leakageScan.duplicate_warning}</AlertBanner>
        )}

        <div className="overflow-x-auto max-h-64 border border-[#E5EAF3] rounded-lg">
          <table className="w-full text-xs text-left">
            <thead className="bg-[#F8FAFF] border-b border-[#E5EAF3] sticky top-0">
              <tr>
                <th className="p-2.5">Use</th>
                <th className="p-2.5">Feature</th>
                <th className="p-2.5">Type / Role</th>
                <th className="p-2.5">Missing</th>
                <th className="p-2.5">Leakage Assessment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E5EAF3]">
              {(leakageScan?.features || []).map((f: any) => {
                const blocked =
                  (excludeLeakage && (f.severity === 'excluded_auto' || f.severity === 'leakage_risk')) ||
                  (!allowText && f.inferred_dtype === 'text');
                const checked = !blocked && selectedFeatures.includes(f.column_name);
                return (
                  <tr key={f.column_name} className={blocked ? 'bg-slate-50 opacity-70' : 'hover:bg-slate-50'}>
                    <td className="p-2.5">
                      <input
                        type="checkbox"
                        disabled={blocked}
                        checked={checked}
                        onChange={() => toggleItem(selectedFeatures, f.column_name, setSelectedFeatures)}
                        className="accent-[#2563EB] h-4 w-4"
                      />
                    </td>
                    <td className="p-2.5 font-semibold text-[#102A56]">{f.column_name}</td>
                    <td className="p-2.5">
                      <Badge tone="neutral">{f.inferred_dtype}</Badge>{' '}
                      {f.semantic_role !== 'unmapped' && <Badge tone="blue">{f.semantic_role}</Badge>}
                    </td>
                    <td className="p-2.5 tabular-nums">{f.missing_pct}%</td>
                    <td className="p-2.5">
                      {f.severity === 'ok' ? (
                        <Badge tone="success">Safe</Badge>
                      ) : (
                        <span className="text-[11px] text-[#D97706] flex items-center gap-1">
                          <ShieldAlert className="w-3.5 h-3.5 shrink-0" />
                          {f.reasons.join(' ')}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Step 3: Algorithms & Split Config */}
      <Card className="p-5 space-y-4">
        <h2 className="text-sm font-display font-bold text-[#102A56]">
          3. Model Selection & Training Pipeline Configuration
        </h2>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
          {ALGOS.map((a) => {
            const unavailable = a.id === 'xgboost' && targetInfo && !targetInfo.xgboost_available;
            const active = !unavailable && selectedAlgos.includes(a.id);
            return (
              <button
                key={a.id}
                type="button"
                disabled={unavailable}
                onClick={() => toggleItem(selectedAlgos, a.id, setSelectedAlgos)}
                className={`p-3 rounded-xl border text-left text-xs transition-all ${
                  active
                    ? 'bg-[#EFF6FF] border-[#2563EB] text-[#102A56] font-semibold shadow-sm'
                    : 'bg-white border-[#E5EAF3] text-[#64748B] hover:border-[#2563EB]'
                } disabled:opacity-45`}
              >
                <div>{a.label}</div>
                {unavailable && <div className="text-[10px] text-[#DC2626] mt-0.5">Not installed</div>}
              </button>
            );
          })}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Test Split Ratio</label>
            <input
              type="number"
              step={0.05}
              min={0.1}
              max={0.45}
              value={testSize}
              onChange={(e) => setTestSize(Number(e.target.value))}
              className="w-full px-2.5 py-1.5 border border-[#E5EAF3] rounded-lg tabular-nums"
            />
          </div>
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">CV Folds</label>
            <input
              type="number"
              min={2}
              max={10}
              value={cvFolds}
              onChange={(e) => setCvFolds(Number(e.target.value))}
              className="w-full px-2.5 py-1.5 border border-[#E5EAF3] rounded-lg tabular-nums"
            />
          </div>
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Random Seed</label>
            <input
              type="number"
              value={seed}
              onChange={(e) => setSeed(Number(e.target.value))}
              className="w-full px-2.5 py-1.5 border border-[#E5EAF3] rounded-lg tabular-nums"
            />
          </div>
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Class Balancing</label>
            <select
              value={classBalance}
              onChange={(e) => setClassBalance(e.target.value as any)}
              className="w-full px-2.5 py-1.5 border border-[#E5EAF3] rounded-lg bg-white"
            >
              <option value="balanced">Balanced Weights</option>
              <option value="none">Unweighted</option>
            </select>
          </div>
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Split Strategy</label>
            <select
              value={splitStrategy}
              onChange={(e) => setSplitStrategy(e.target.value as any)}
              className="w-full px-2.5 py-1.5 border border-[#E5EAF3] rounded-lg bg-white"
            >
              <option value="stratified">Stratified Split</option>
              <option value="time">Chronological (Time)</option>
              <option value="group">Group-Aware Split</option>
            </select>
          </div>
          {splitStrategy !== 'stratified' && (
            <div>
              <label className="block font-semibold text-[#64748B] mb-1">Split Column</label>
              <select
                value={splitColumn}
                onChange={(e) => setSplitColumn(e.target.value)}
                className="w-full px-2.5 py-1.5 border border-[#E5EAF3] rounded-lg bg-white"
              >
                <option value="">Select column...</option>
                {activeDetail.profile.columns.map((c) => (
                  <option key={c.name} value={c.name}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#E5EAF3]">
          <div className="flex flex-wrap gap-4 text-xs">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={deduplicateSplit}
                onChange={(e) => setDeduplicateSplit(e.target.checked)}
                className="accent-[#2563EB]"
              />
              Group Duplicate Feature Rows Across Split
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={tuning}
                onChange={(e) => setTuning(e.target.checked)}
                className="accent-[#2563EB]"
              />
              Enable Hyperparameter Tuning (RandomizedSearchCV on Train Set)
            </label>
          </div>

          <Button
            onClick={() => trainMut.mutate()}
            disabled={!targetConfirmed || !selectedAlgos.length || !selectedFeatures.length || trainMut.isPending}
          >
            <Play className="w-4 h-4" />
            {trainMut.isPending ? 'Launching Training...' : `Train ${selectedAlgos.length} Model(s)`}
          </Button>
        </div>

        {trainError && <AlertBanner tone="critical">{trainError}</AlertBanner>}
      </Card>

      {/* Active / Past Training Runs & Model Comparison */}
      {models.length > 0 && (
        <Card className="p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              4. Trained Models & Held-Out Comparison
            </h2>
            <span className="text-xs text-[#64748B]">{models.length} model run(s)</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-[#E5EAF3] text-[#64748B]">
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 px-2">Status</th>
                  <th className="py-2 px-2">Accuracy</th>
                  <th className="py-2 px-2">Macro F1</th>
                  <th className="py-2 px-2">Weighted F1</th>
                  <th className="py-2 px-2">ROC-AUC</th>
                  <th className="py-2 px-2">CV Macro F1</th>
                  <th className="py-2 px-2">Time</th>
                  <th className="py-2 pl-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5EAF3] tabular-nums">
                {models.map((m) => (
                  <tr
                    key={m.id}
                    className={
                      m.id === inspectedModel?.id ? 'bg-[#F5F8FF]' : 'hover:bg-slate-50'
                    }
                  >
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[#102A56] flex items-center gap-1.5">
                        {m.display_name}
                        {m.is_selected && (
                          <Badge tone="success">
                            <Award className="w-3 h-3" /> Champion
                          </Badge>
                        )}
                      </div>
                      <div className="text-[11px] text-[#64748B]">
                        Target: {m.target_column} ({m.metrics?.split_strategy_used || 'pending'})
                      </div>
                    </td>
                    <td className="py-2.5 px-2">
                      {m.status === 'completed' ? (
                        <Badge tone="success">Completed</Badge>
                      ) : m.status === 'failed' ? (
                        <Badge tone="critical" className="max-w-[180px] truncate">
                          Failed: {m.error_message}
                        </Badge>
                      ) : (
                        <Badge tone="blue">
                          {m.status} ({m.progress_pct}%)
                        </Badge>
                      )}
                    </td>
                    <td className="py-2.5 px-2">{m.metrics?.accuracy ?? '—'}</td>
                    <td className="py-2.5 px-2 font-bold text-[#2563EB]">{m.metrics?.f1_macro ?? '—'}</td>
                    <td className="py-2.5 px-2 font-semibold">{m.metrics?.f1_weighted ?? '—'}</td>
                    <td className="py-2.5 px-2">{m.metrics?.roc_auc ?? '—'}</td>
                    <td className="py-2.5 px-2">
                      {m.metrics?.cv?.mean_f1_macro !== undefined && m.metrics?.cv?.mean_f1_macro !== null
                        ? `${m.metrics.cv.mean_f1_macro} (±${m.metrics.cv.std_f1_macro})`
                        : '—'}
                    </td>
                    <td className="py-2.5 px-2">{m.duration_seconds ? `${m.duration_seconds}s` : '—'}</td>
                    <td className="py-2.5 pl-2 text-right space-x-1 whitespace-nowrap">
                      {m.status === 'completed' && (
                        <>
                          <Button size="sm" variant="outline" onClick={() => setInspectedModelId(m.id)}>
                            Inspect
                          </Button>
                          {!m.is_selected && (
                            <Button size="sm" variant="ghost" onClick={() => selectMut.mutate(m.id)}>
                              Set Champion
                            </Button>
                          )}
                        </>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => deleteMut.mutate(m.id)}>
                        <Trash2 className="w-3.5 h-3.5 text-[#DC2626]" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {completedModels.find((m) => m.is_selected)?.selection_reason && (
            <AlertBanner tone="success" title="Champion Model Selection Rationale">
              {completedModels.find((m) => m.is_selected)?.selection_reason}
            </AlertBanner>
          )}
        </Card>
      )}

      {/* Detailed Evaluation + Explainability */}
      {inspectedModel && (
        <div className="space-y-5">
          {completedModels.length >= 2 && (
            <ChartCard
              title="Model Comparison (Held-Out Test Metrics)"
              subtitle="Macro F1 prioritizes balanced recall across minority satisfaction classes"
              exportName="model_comparison"
            >
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={comparisonChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis domain={[0, 1]} tick={{ fontSize: 11, fill: '#64748B' }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="Macro F1" fill="#2563EB" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Weighted F1" fill="#60A5FA" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Accuracy" fill="#102A56" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Confusion Matrix */}
            <Card className="p-5">
              <h3 className="text-sm font-display font-bold text-[#102A56] mb-1">
                Confusion Matrix — {inspectedModel.display_name}
              </h3>
              <p className="text-xs text-[#64748B] mb-3">
                Held-out test set ({inspectedModel.metrics.test_rows.toLocaleString()} rows) • Rows = Actual, Cols = Predicted
              </p>
              <div className="overflow-x-auto">
                <table className="text-xs border-collapse w-full">
                  <thead>
                    <tr>
                      <th className="p-2 text-left text-[#64748B]">Actual \ Pred</th>
                      {inspectedModel.metrics.class_names.map((c) => (
                        <th key={c} className="p-2 text-center font-semibold text-[#102A56]">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {inspectedModel.metrics.confusion_matrix.map((row, rIdx) => {
                      const rowMax = Math.max(1, ...row);
                      return (
                        <tr key={rIdx}>
                          <td className="p-2 font-semibold text-[#102A56]">
                            {inspectedModel.metrics.class_names[rIdx]}
                          </td>
                          {row.map((val, cIdx) => {
                            const isDiag = rIdx === cIdx;
                            const alpha = 0.08 + (val / rowMax) * 0.55;
                            return (
                              <td
                                key={cIdx}
                                style={{
                                  backgroundColor: isDiag
                                    ? `rgba(37, 99, 235, ${alpha})`
                                    : val > 0
                                    ? `rgba(217, 119, 6, ${alpha * 0.7})`
                                    : '#F8FAFC',
                                }}
                                className="p-2.5 text-center border border-white tabular-nums font-semibold"
                              >
                                {val}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>

            {/* Per-Class Classification Report */}
            <Card className="p-5">
              <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">
                Class-Wise Classification Report
              </h3>
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-[#E5EAF3] text-[#64748B]">
                    <th className="py-2">Class</th>
                    <th className="py-2">Precision</th>
                    <th className="py-2">Recall</th>
                    <th className="py-2">F1-Score</th>
                    <th className="py-2">Support</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E5EAF3] tabular-nums">
                  {inspectedModel.metrics.class_names.map((cname) => {
                    const row = inspectedModel.metrics.classification_report[cname] || {};
                    return (
                      <tr key={cname}>
                        <td className="py-2 font-semibold text-[#102A56]">{cname}</td>
                        <td className="py-2">{row.precision?.toFixed(3)}</td>
                        <td className="py-2">{row.recall?.toFixed(3)}</td>
                        <td className="py-2 font-bold text-[#2563EB]">{row['f1-score']?.toFixed(3)}</td>
                        <td className="py-2">{row.support}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
          </div>

          {/* Explainability */}
          <AlertBanner tone="info" title="Interpretability vs Causation">
            <div className="flex items-center gap-1.5">
              <Info className="w-3.5 h-3.5 shrink-0" />
              <span>{inspectedModel.explainability.causation_disclaimer}</span>
            </div>
          </AlertBanner>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <ChartCard
              title="Held-Out Permutation Feature Importance"
              subtitle="Drop in test Macro F1 when feature is shuffled"
              exportName="permutation_importance"
            >
              <ResponsiveContainer width="100%" height={260}>
                <BarChart
                  data={(inspectedModel.explainability.permutation_importance || []).slice(0, 10)}
                  layout="vertical"
                  margin={{ left: 35 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis type="category" dataKey="feature" width={120} tick={{ fontSize: 11, fill: '#14213D' }} />
                  <Tooltip />
                  <Bar dataKey="importance_mean" name="Mean Δ Macro F1" fill="#2563EB" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>

            <ChartCard
              title={`Global Feature Attribution (${inspectedModel.explainability.attribution_method})`}
              subtitle="Mean absolute prediction probability attribution"
              exportName="feature_attribution"
            >
              <ResponsiveContainer width="100%" height={260}>
                <BarChart
                  data={(inspectedModel.explainability.attribution_summary || []).slice(0, 10)}
                  layout="vertical"
                  margin={{ left: 35 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#64748B' }} />
                  <YAxis type="category" dataKey="feature" width={120} tick={{ fontSize: 11, fill: '#14213D' }} />
                  <Tooltip />
                  <Bar dataKey="mean_abs_attribution" name="Mean |Attribution|" fill="#102A56" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>
          </div>
        </div>
      )}
    </div>
  );
};
