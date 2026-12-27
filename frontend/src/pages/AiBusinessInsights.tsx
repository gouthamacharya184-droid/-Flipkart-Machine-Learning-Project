import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Database, Send, Sparkles } from 'lucide-react';
import { api } from '../api/client';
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

const SAMPLE_QUESTIONS = [
  'Which service channel performs best?',
  'Which category has the lowest satisfaction?',
  'What factors are associated with low CSAT?',
  'Which agent groups need attention?',
  'Does handling time relate to customer satisfaction?',
  'What are the most frequent customer complaints?',
];

export const AiBusinessInsights: React.FC = () => {
  const { activeDatasetId, filters, minAgentSamples, defaultStatus, refreshDefaultDataset } = useWorkspace();
  const [question, setQuestion] = useState('');
  const [history, setHistory] = useState<{ q: string; answer: string; llmUsed: boolean }[]>([]);

  const { data: insights, isLoading } = useQuery({
    queryKey: ['insights', activeDatasetId, filters, minAgentSamples],
    queryFn: () => api.getInsights(activeDatasetId!, filters, minAgentSamples),
    enabled: Boolean(activeDatasetId),
  });

  const askMut = useMutation({
    mutationFn: (qText: string) => api.askInsights(activeDatasetId!, qText, filters, minAgentSamples),
    onSuccess: (res, qText) => {
      setHistory((prev) => [...prev, { q: qText, answer: res.answer, llmUsed: Boolean(res.llm_used) }]);
      setQuestion('');
    },
  });

  if (!activeDatasetId) {
    if (defaultStatus && defaultStatus.status !== 'error') {
      return <StartupSyncCard status={defaultStatus} onRetry={() => refreshDefaultDataset()} />;
    }
    return (
      <EmptyState
        icon={Database}
        title="No Dataset Available for Business Intelligence"
        description="Wait for the default Google Drive dataset to sync or manage datasets in Dataset Management."
        action={
          <Link to="/datasets">
            <Button>Dataset Management</Button>
          </Link>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="AI Business Intelligence"
        subtitle="Factual natural-language synthesis grounded strictly in verified Python & SciPy calculations."
        actions={
          insights?.llm_status && (
            <Badge tone={insights.llm_status.configured ? 'success' : 'blue'}>
              {insights.llm_status.configured
                ? `LLM Active: ${insights.llm_status.provider}`
                : 'Offline Deterministic Insights Engine'}
            </Badge>
          )
        }
      />

      {isLoading ? (
        <div className="py-12 text-center text-sm text-[#64748B]">Synthesizing verified analytical findings...</div>
      ) : !insights?.available ? (
        <AlertBanner tone="info">No matching records exist under active filters.</AlertBanner>
      ) : (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {insights.summary_cards.map((c: any, idx: number) => (
              <Card key={idx} className="p-4">
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <span className="text-xs font-semibold text-[#64748B] uppercase tracking-wide">
                    {c.title}
                  </span>
                  <Badge tone={c.severity === 'critical' ? 'critical' : c.severity === 'warning' ? 'warning' : 'blue'}>
                    {c.severity}
                  </Badge>
                </div>
                <div className="text-base font-display font-bold text-[#102A56]">{c.metric}</div>
                <p className="text-xs text-[#64748B] mt-1.5 leading-relaxed">{c.detail}</p>
              </Card>
            ))}
          </div>

          <Card className="p-5">
            <h2 className="text-sm font-display font-bold text-[#102A56] mb-3">
              Verified Operational Recommendations
            </h2>
            <ul className="space-y-2 text-xs text-[#14213D]">
              {insights.recommendations.map((rec: string, i: number) => (
                <li key={i} className="flex items-start gap-2 p-2.5 rounded-lg bg-[#F8FAFF] border border-[#E5EAF3]">
                  <Sparkles className="w-4 h-4 text-[#2563EB] shrink-0 mt-0.5" />
                  <span>{rec}</span>
                </li>
              ))}
            </ul>
          </Card>
        </>
      )}

      {/* Interactive Analytics Assistant */}
      <Card className="p-5 space-y-4">
        <div>
          <h2 className="text-sm font-display font-bold text-[#102A56]">Ask the Analytics Assistant</h2>
          <p className="text-xs text-[#64748B]">
            Questions are answered strictly from verified dataset statistics (zero fabrication, works with or without an LLM key).
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {SAMPLE_QUESTIONS.map((sq) => (
            <button
              key={sq}
              type="button"
              onClick={() => askMut.mutate(sq)}
              disabled={askMut.isPending}
              className="px-3 py-1.5 text-xs bg-[#F5F8FF] border border-[#DBEAFE] text-[#102A56] rounded-lg hover:bg-[#EFF6FF] hover:border-[#2563EB] transition-colors"
            >
              {sq}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (question.trim()) askMut.mutate(question.trim());
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            placeholder="Ask a question about channels, categories, handling time, agent groups, or ML findings..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            className="flex-1 px-3.5 py-2 text-sm bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
          />
          <Button type="submit" disabled={!question.trim() || askMut.isPending}>
            <Send className="w-4 h-4" />
            {askMut.isPending ? 'Analyzing...' : 'Ask'}
          </Button>
        </form>

        {history.length > 0 && (
          <div className="space-y-3 pt-2">
            {history.map((item, idx) => (
              <div key={idx} className="p-4 rounded-xl bg-[#F8FAFF] border border-[#E5EAF3] space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-[#102A56]">Q: {item.q}</span>
                  <Badge tone={item.llmUsed ? 'success' : 'blue'}>
                    {item.llmUsed ? 'LLM Narrative (Fact-Grounded)' : 'Verified Statistical Engine'}
                  </Badge>
                </div>
                <div className="text-xs text-[#14213D] whitespace-pre-line leading-relaxed">
                  {item.answer}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
