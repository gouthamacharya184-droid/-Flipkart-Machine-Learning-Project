import React, { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { CheckCircle2, Cpu, ShieldCheck, Sliders } from 'lucide-react';
import { api } from '../api/client';
import { useWorkspace } from '../context/WorkspaceContext';
import { AlertBanner, Badge, Button, Card, SectionHeader } from '../components/ui/Primitives';

export const SettingsProjectInfo: React.FC = () => {
  const { minAgentSamples, setMinAgentSamples } = useWorkspace();
  const [provider, setProvider] = useState('none');
  const [apiKey, setApiKey] = useState('');
  const [modelName, setModelName] = useState('');

  const { data: health } = useQuery({ queryKey: ['health'], queryFn: api.getHealth });
  const { data: settingsData, refetch } = useQuery({ queryKey: ['settings'], queryFn: api.getSettings });

  const saveLlmMut = useMutation({
    mutationFn: () =>
      api.updateLlmSettings({
        provider,
        api_key: apiKey || undefined,
        model: modelName || undefined,
      }),
    onSuccess: () => {
      setApiKey('');
      refetch();
    },
  });

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Settings & Project Information"
        subtitle="Runtime environment diagnostics, analytical reliability guardrails, optional LLM configuration, and ML methodology."
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card className="p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-[#2563EB]" />
            <h2 className="text-sm font-display font-bold text-[#102A56]">System & Backend Runtime</h2>
          </div>
          {health ? (
            <div className="space-y-2 text-xs">
              <div className="flex justify-between py-1.5 border-b border-[#E5EAF3]">
                <span className="text-[#64748B]">API Status</span>
                <Badge tone="success">
                  <CheckCircle2 className="w-3 h-3" /> Online
                </Badge>
              </div>
              <div className="flex justify-between py-1.5 border-b border-[#E5EAF3]">
                <span className="text-[#64748B]">Database Backend</span>
                <span className="font-semibold text-[#102A56] uppercase">{health.database_backend}</span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-[#E5EAF3]">
                <span className="text-[#64748B]">Max Upload Limit</span>
                <span className="font-semibold tabular-nums">{settingsData?.max_upload_mb || 150} MB</span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-[#E5EAF3]">
                <span className="text-[#64748B]">XGBoost Support</span>
                <Badge tone={health.capabilities.xgboost ? 'success' : 'neutral'}>
                  {health.capabilities.xgboost ? 'Installed' : 'Not Installed'}
                </Badge>
              </div>
              <div className="flex justify-between py-1.5">
                <span className="text-[#64748B]">SHAP Library</span>
                <Badge tone={health.capabilities.shap ? 'success' : 'blue'}>
                  {health.capabilities.shap ? 'Installed (SHAP)' : 'Perturbation Attribution Active'}
                </Badge>
              </div>
            </div>
          ) : (
            <div className="text-xs text-[#64748B]">Checking backend health...</div>
          )}
        </Card>

        <Card className="p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Sliders className="w-4 h-4 text-[#2563EB]" />
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              Analytical & Statistical Guardrails
            </h2>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <label className="block font-semibold text-[#64748B] mb-1">
                Minimum Agent Sample Threshold (n)
              </label>
              <input
                type="number"
                min={1}
                max={500}
                value={minAgentSamples}
                onChange={(e) => setMinAgentSamples(Math.max(1, Number(e.target.value) || 20))}
                className="w-32 px-3 py-1.5 border border-[#E5EAF3] rounded-lg tabular-nums"
              />
              <p className="text-[#64748B] mt-1">
                Agents below this interaction count are excluded from rankings in CSAT Intelligence & AI Insights.
              </p>
            </div>
            <div className="p-3 rounded-lg bg-[#F8FAFF] border border-[#E5EAF3] flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#16A34A] shrink-0" />
              <span>
                PII masking in dataset previews, CSV formula-injection sanitization, and train/test pipeline isolation are permanently enforced.
              </span>
            </div>
          </div>
        </Card>
      </div>

      {/* Optional LLM Configuration */}
      <Card className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-display font-bold text-[#102A56]">
              Optional Generative AI Narrative Layer
            </h2>
            <p className="text-xs text-[#64748B]">
              The platform runs 100% deterministically without an API key. Optionally provide a session-only LLM key to polish verified statistical outputs. Keys are kept strictly in memory and never returned or logged.
            </p>
          </div>
          <Badge tone={settingsData?.llm?.configured ? 'success' : 'blue'}>
            {settingsData?.llm?.configured ? `Active: ${settingsData.llm.provider}` : 'Rule-Based Engine Active'}
          </Badge>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs items-end">
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Provider</label>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="w-full px-3 py-2 border border-[#E5EAF3] rounded-lg bg-white"
            >
              <option value="none">None (Deterministic Engine)</option>
              <option value="gemini">Google Gemini</option>
              <option value="openai">OpenAI</option>
              <option value="groq">Groq</option>
            </select>
          </div>
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Session API Key</label>
            <input
              type="password"
              placeholder="Never exposed after save"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              className="w-full px-3 py-2 border border-[#E5EAF3] rounded-lg"
            />
          </div>
          <div>
            <label className="block font-semibold text-[#64748B] mb-1">Model Name (Optional)</label>
            <input
              type="text"
              placeholder="e.g. gemini-2.0-flash"
              value={modelName}
              onChange={(e) => setModelName(e.target.value)}
              className="w-full px-3 py-2 border border-[#E5EAF3] rounded-lg"
            />
          </div>
          <Button onClick={() => saveLlmMut.mutate()} disabled={saveLlmMut.isPending}>
            {saveLlmMut.isPending ? 'Saving...' : 'Update Session LLM'}
          </Button>
        </div>

        {saveLlmMut.isSuccess && (
          <AlertBanner tone="success">Session LLM configuration updated.</AlertBanner>
        )}
      </Card>

      <Card className="p-5 space-y-2 text-xs text-[#14213D]">
        <h3 className="text-sm font-display font-bold text-[#102A56]">Platform Methodology & Architecture</h3>
        <p className="text-[#64748B] leading-relaxed">
          <b>Flipkart Customer Service Satisfaction Analytics & Prediction Platform</b> is built with React, TypeScript, Tailwind CSS, Recharts, FastAPI, Pandas, SciPy, Scikit-learn, XGBoost, ReportLab, and SQLAlchemy. All calculations operate dynamically on uploaded CSV schemas without hardcoded assumptions.
        </p>
      </Card>
    </div>
  );
};
