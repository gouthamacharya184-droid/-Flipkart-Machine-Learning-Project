import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { BrainCircuit, Download, FlaskConical, Sparkles, UploadCloud } from 'lucide-react';
import { api, apiUrl } from '../api/client';
import { MLModelRun } from '../api/types';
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

export const PredictionStudio: React.FC = () => {
  const { activeDatasetId, activeModelId, setActiveModelId, defaultStatus, refreshDefaultDataset } = useWorkspace();
  const [formValues, setFormValues] = useState<Record<string, any>>({});
  const [batchFile, setBatchFile] = useState<File | null>(null);

  const { data: modelsData } = useQuery({
    queryKey: ['models', activeDatasetId],
    queryFn: () => api.listModels(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
  });

  const completedModels: MLModelRun[] = (modelsData?.models || []).filter((m) => m.status === 'completed');

  useEffect(() => {
    if (!completedModels.length) return;
    if (!activeModelId || !completedModels.some((m) => m.id === activeModelId)) {
      const champ = completedModels.find((m) => m.is_selected) || completedModels[0];
      setActiveModelId(champ.id);
    }
  }, [completedModels, activeModelId, setActiveModelId]);

  const selectedModelId = completedModels.some((m) => m.id === activeModelId)
    ? activeModelId
    : completedModels[0]?.id || null;

  const { data: schema } = useQuery({
    queryKey: ['model-schema', selectedModelId],
    queryFn: () => api.getModelSchema(selectedModelId!),
    enabled: Boolean(selectedModelId),
  });

  useEffect(() => {
    if (!schema?.feature_schemas) return;
    const initial: Record<string, any> = {};
    for (const fs of schema.feature_schemas) {
      initial[fs.name] = fs.default ?? '';
    }
    setFormValues(initial);
  }, [schema]);

  const { data: predHistory, refetch: refetchHistory } = useQuery({
    queryKey: ['predictions-history', activeDatasetId],
    queryFn: () => api.listPredictions(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
  });

  const singleMut = useMutation({
    mutationFn: () => api.predictSingle(selectedModelId!, formValues),
    onSuccess: () => refetchHistory(),
  });

  const batchMut = useMutation({
    mutationFn: (file: File) => api.predictBatch(selectedModelId!, file),
    onSuccess: () => refetchHistory(),
  });

  if (!activeDatasetId) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={BrainCircuit}
        title="No Dataset Selected"
        description="Sync the default Google Drive dataset or upload a CSV in Dataset Management, then train a model in ML Laboratory."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  if (completedModels.length === 0) {
    return (
      <EmptyState
        icon={FlaskConical}
        title="Train a Compatible ML Model First"
        description="Predictions are strictly blocked until at least one model has been trained and evaluated in the Machine Learning Laboratory."
        action={
          <Link to="/ml-lab">
            <Button>Open ML Laboratory</Button>
          </Link>
        }
      />
    );
  }

  const singleResult = singleMut.data;
  const batchResult = batchMut.data;

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Prediction Studio"
        subtitle="Dynamic single-interaction scoring with local probability attributions and batch CSV inference."
        actions={
          <select
            value={selectedModelId || ''}
            onChange={(e) => setActiveModelId(e.target.value)}
            className="px-3 py-2 text-xs font-semibold bg-white border border-[#E5EAF3] rounded-lg"
          >
            {completedModels.map((m) => (
              <option key={m.id} value={m.id}>
                {m.display_name} — Macro F1: {m.metrics?.f1_macro} {m.is_selected ? '(Champion)' : ''}
              </option>
            ))}
          </select>
        }
      />

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Dynamic Input Form */}
        <Card className="p-5 xl:col-span-7 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              Single Interaction Prediction ({schema?.target_column})
            </h2>
            <Badge tone="blue">{schema?.feature_schemas?.length || 0} model inputs</Badge>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            {(schema?.feature_schemas || []).map((fs: any) => (
              <div key={fs.name}>
                <label className="block text-xs font-semibold text-[#102A56] mb-1">
                  {fs.name}{' '}
                  <span className="text-[11px] font-normal text-[#64748B]">({fs.type})</span>
                </label>
                {fs.type === 'categorical' ? (
                  <select
                    value={formValues[fs.name] ?? ''}
                    onChange={(e) => setFormValues((p) => ({ ...p, [fs.name]: e.target.value }))}
                    className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                  >
                    <option value="">(Missing / Impute via pipeline)</option>
                    {(fs.options || []).map((opt: string) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                ) : fs.type === 'numerical' ? (
                  <input
                    type="number"
                    step="any"
                    placeholder={
                      fs.min !== null ? `Range ${fs.min}..${fs.max} (leave blank to impute)` : 'Numeric'
                    }
                    value={formValues[fs.name] ?? ''}
                    onChange={(e) => setFormValues((p) => ({ ...p, [fs.name]: e.target.value }))}
                    className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg tabular-nums"
                  />
                ) : (
                  <input
                    type="text"
                    value={formValues[fs.name] ?? ''}
                    onChange={(e) => setFormValues((p) => ({ ...p, [fs.name]: e.target.value }))}
                    className="w-full px-3 py-2 text-xs bg-white border border-[#E5EAF3] rounded-lg"
                  />
                )}
              </div>
            ))}
          </div>

          <div className="pt-2 flex items-center gap-3">
            <Button onClick={() => singleMut.mutate()} disabled={singleMut.isPending || !selectedModelId}>
              <Sparkles className="w-4 h-4" />
              {singleMut.isPending ? 'Predicting...' : 'Predict Satisfaction Class'}
            </Button>
          </div>

          {singleMut.error && (
            <AlertBanner tone="critical">{(singleMut.error as Error).message}</AlertBanner>
          )}
        </Card>

        {/* Single Prediction Output */}
        <Card className="p-5 xl:col-span-5 space-y-4">
          <h2 className="text-sm font-display font-bold text-[#102A56]">Prediction Output & Local Drivers</h2>
          {!singleResult ? (
            <div className="py-12 text-center text-xs text-[#64748B]">
              Submit interaction features on the left to compute predicted CSAT class, probabilities, confidence, and local feature impacts.
            </div>
          ) : (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-[#EFF6FF] border border-[#BFDBFE] flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold text-[#64748B]">Predicted Class</div>
                  <div className="text-2xl font-display font-bold text-[#102A56] mt-0.5">
                    {singleResult.predicted_class}
                  </div>
                </div>
                <div className="text-right">
                  <Badge
                    tone={
                      singleResult.confidence_level === 'high'
                        ? 'success'
                        : singleResult.confidence_level === 'moderate'
                        ? 'blue'
                        : 'warning'
                    }
                  >
                    Confidence: {singleResult.confidence !== null ? `${(singleResult.confidence * 100).toFixed(1)}%` : 'N/A'} (
                    {singleResult.confidence_level})
                  </Badge>
                  <div className="text-[11px] text-[#64748B] mt-1">
                    Model {singleResult.model_id.slice(0, 8)} • {new Date(singleResult.prediction_timestamp).toLocaleTimeString()}
                  </div>
                </div>
              </div>

              {singleResult.probabilities?.length > 0 && (
                <div className="h-44">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={singleResult.probabilities} layout="vertical" margin={{ left: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5EAF3" />
                      <XAxis type="number" domain={[0, 1]} tick={{ fontSize: 10, fill: '#64748B' }} />
                      <YAxis type="category" dataKey="class_label" width={90} tick={{ fontSize: 11, fill: '#14213D' }} />
                      <Tooltip />
                      <Bar dataKey="probability" fill="#2563EB" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              {singleResult.contributing_features?.length > 0 && (
                <div>
                  <div className="text-xs font-semibold text-[#102A56] mb-2">
                    Top Local Feature Contributions (Probability Δ vs Baseline)
                  </div>
                  <div className="space-y-1.5">
                    {singleResult.contributing_features.slice(0, 6).map((cf: any) => (
                      <div
                        key={cf.feature}
                        className="flex items-center justify-between text-xs px-2.5 py-1.5 rounded-lg bg-[#F8FAFF] border border-[#E5EAF3]"
                      >
                        <span className="truncate max-w-[190px]">
                          <b>{cf.feature}</b> = {cf.input_value ?? 'imputed'}
                        </span>
                        <span
                          className={`font-semibold tabular-nums ${
                            cf.probability_impact >= 0 ? 'text-[#16A34A]' : 'text-[#DC2626]'
                          }`}
                        >
                          {cf.probability_impact >= 0 ? '+' : ''}
                          {cf.probability_impact}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>
      </div>

      {/* Batch Prediction */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-display font-bold text-[#102A56]">Batch CSV Prediction</h2>
            <p className="text-xs text-[#64748B]">
              Upload a CSV matching the trained model features to score multiple interactions and download formula-safe results.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => setBatchFile(e.target.files?.[0] || null)}
              className="text-xs"
            />
            <Button
              size="sm"
              disabled={!batchFile || batchMut.isPending}
              onClick={() => batchFile && batchMut.mutate(batchFile)}
            >
              <UploadCloud className="w-3.5 h-3.5" />
              {batchMut.isPending ? 'Scoring...' : 'Run Batch Predictions'}
            </Button>
          </div>
        </div>

        {batchMut.error && <AlertBanner tone="critical">{(batchMut.error as Error).message}</AlertBanner>}

        {batchResult && (
          <div className="space-y-3 pt-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-2">
                <Badge tone="success">{batchResult.total_rows.toLocaleString()} rows scored</Badge>
                {batchResult.mean_confidence !== null && (
                  <Badge tone="blue">Mean confidence {(batchResult.mean_confidence * 100).toFixed(1)}%</Badge>
                )}
                {batchResult.predicted_distribution.map((d: any) => (
                  <Badge key={d.class_label} tone="neutral">
                    {d.class_label}: {d.count}
                  </Badge>
                ))}
              </div>
              <a
                href={apiUrl(`/api/models/batch-download/${batchResult.download_filename}`)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2563EB] text-white text-xs font-semibold hover:bg-[#1D4ED8]"
              >
                <Download className="w-3.5 h-3.5" />
                Download Batch Predictions CSV
              </a>
            </div>
          </div>
        )}
      </Card>

      {/* Prediction Audit History */}
      {predHistory?.predictions?.length > 0 && (
        <Card className="p-5">
          <h3 className="text-sm font-display font-bold text-[#102A56] mb-3">Recent Predictions Log</h3>
          <div className="space-y-2 text-xs">
            {predHistory.predictions.slice(0, 8).map((p: any) => (
              <div
                key={p.id}
                className="p-2.5 rounded-lg border border-[#E5EAF3] bg-[#F8FAFF] flex items-center justify-between"
              >
                <div>
                  <Badge tone="blue">{p.mode}</Badge>{' '}
                  <span className="font-semibold text-[#102A56] ml-1">
                    {p.mode === 'single'
                      ? `Predicted: ${p.output_summary.predicted_class}`
                      : `Scored ${p.output_summary.total_rows} rows (${p.input_summary.filename})`}
                  </span>
                </div>
                <span className="text-[#64748B]">{new Date(p.created_at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
};
