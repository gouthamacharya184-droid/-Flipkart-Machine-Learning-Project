import React, { useRef } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Cloud,
  Download,
  Info,
  Loader2,
  LucideIcon,
  AlertTriangle,
  RefreshCw,
} from 'lucide-react';
import { DefaultDatasetStatus } from '../../api/types';

export const Card: React.FC<{
  children: React.ReactNode;
  className?: string;
}> = ({ children, className = '' }) => (
  <div className={`bg-white border border-[#E5EAF3] rounded-xl shadow-card ${className}`}>
    {children}
  </div>
);

export const SectionHeader: React.FC<{
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => (
  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-5">
    <div>
      <h1 className="text-xl sm:text-2xl font-display font-bold text-[#102A56] tracking-tight">{title}</h1>
      {subtitle && <p className="text-sm text-[#64748B] mt-0.5">{subtitle}</p>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export const Badge: React.FC<{
  children: React.ReactNode;
  tone?: 'blue' | 'navy' | 'success' | 'warning' | 'critical' | 'neutral';
  className?: string;
}> = ({ children, tone = 'blue', className = '' }) => {
  const map = {
    blue: 'bg-[#EFF6FF] text-[#2563EB] border-[#BFDBFE]',
    navy: 'bg-[#102A56] text-white border-[#102A56]',
    success: 'bg-emerald-50 text-[#16A34A] border-emerald-200',
    warning: 'bg-amber-50 text-[#D97706] border-amber-200',
    critical: 'bg-red-50 text-[#DC2626] border-red-200',
    neutral: 'bg-slate-100 text-[#64748B] border-[#E5EAF3]',
  };
  return (
    <span
      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium border ${map[tone]} ${className}`}
    >
      {children}
    </span>
  );
};

export const StatCard: React.FC<{
  label: string;
  value: string | number;
  description?: string;
  badge?: string;
  tone?: 'blue' | 'success' | 'warning' | 'critical' | 'neutral';
  icon?: LucideIcon;
}> = ({ label, value, description, badge, tone = 'blue', icon: Icon }) => {
  const iconBg = {
    blue: 'bg-[#EFF6FF] text-[#2563EB]',
    success: 'bg-emerald-50 text-[#16A34A]',
    warning: 'bg-amber-50 text-[#D97706]',
    critical: 'bg-red-50 text-[#DC2626]',
    neutral: 'bg-slate-100 text-[#64748B]',
  }[tone];

  return (
    <Card className="p-4 hover:border-[#BFDBFE] transition-colors">
      <div className="flex items-start justify-between gap-2">
        <div className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">{label}</div>
        {Icon && (
          <div className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 ${iconBg}`}>
            <Icon className="w-4 h-4" />
          </div>
        )}
      </div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="text-2xl font-display font-bold text-[#102A56] tabular-nums">{value}</span>
        {badge && <Badge tone={tone}>{badge}</Badge>}
      </div>
      {description && <p className="mt-1.5 text-xs text-[#64748B] leading-relaxed">{description}</p>}
    </Card>
  );
};

export const AlertBanner: React.FC<{
  tone?: 'info' | 'success' | 'warning' | 'critical';
  title?: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}> = ({ tone = 'info', title, children, action }) => {
  const styles = {
    info: 'bg-[#EFF6FF] border-[#BFDBFE] text-[#102A56]',
    success: 'bg-emerald-50 border-emerald-200 text-emerald-950',
    warning: 'bg-amber-50 border-amber-200 text-amber-950',
    critical: 'bg-red-50 border-red-200 text-red-950',
  }[tone];

  const IconComp = {
    info: Info,
    success: CheckCircle2,
    warning: AlertTriangle,
    critical: AlertCircle,
  }[tone];

  const iconColor = {
    info: 'text-[#2563EB]',
    success: 'text-[#16A34A]',
    warning: 'text-[#D97706]',
    critical: 'text-[#DC2626]',
  }[tone];

  return (
    <div className={`rounded-xl border p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${styles}`}>
      <div className="flex items-start gap-2.5">
        <IconComp className={`w-4 h-4 mt-0.5 shrink-0 ${iconColor}`} />
        <div className="text-xs sm:text-sm leading-relaxed">
          {title && <div className="font-semibold mb-0.5">{title}</div>}
          <div>{children}</div>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
};

export const EmptyState: React.FC<{
  icon: LucideIcon;
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ icon: Icon, title, description, action }) => (
  <Card className="p-10 text-center max-w-xl mx-auto my-8">
    <div className="w-12 h-12 rounded-2xl bg-[#EFF6FF] text-[#2563EB] flex items-center justify-center mx-auto mb-4">
      <Icon className="w-6 h-6" />
    </div>
    <h3 className="text-lg font-display font-bold text-[#102A56]">{title}</h3>
    <p className="text-sm text-[#64748B] mt-2 leading-relaxed">{description}</p>
    {action && <div className="mt-5 flex justify-center">{action}</div>}
  </Card>
);

export const ChartCard: React.FC<{
  title: string;
  subtitle?: string;
  exportName?: string;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}> = ({ title, subtitle, exportName = 'chart', headerRight, children, className = '' }) => {
  const containerRef = useRef<HTMLDivElement>(null);

  const exportSvgToPng = () => {
    const svg = containerRef.current?.querySelector('svg');
    if (!svg) return;
    const serializer = new XMLSerializer();
    const svgStr = serializer.serializeToString(svg);
    const svgBlob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(svgBlob);
    const img = new Image();
    img.onload = () => {
      const rect = svg.getBoundingClientRect();
      const scale = 2;
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(600, rect.width * scale);
      canvas.height = Math.max(360, rect.height * scale);
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.fillStyle = '#FFFFFF';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const pngUrl = canvas.toDataURL('image/png');
        const a = document.createElement('a');
        a.href = pngUrl;
        a.download = `${exportName}.png`;
        a.click();
      }
      URL.revokeObjectURL(url);
    };
    img.src = url;
  };

  return (
    <Card className={`p-5 flex flex-col min-w-0 ${className}`}>
      <div className="flex items-start justify-between gap-2 mb-4">
        <div className="min-w-0">
          <h3 className="text-sm font-display font-bold text-[#102A56] truncate">{title}</h3>
          {subtitle && <p className="text-xs text-[#64748B] mt-0.5">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {headerRight}
          <button
            type="button"
            onClick={exportSvgToPng}
            title="Export chart as PNG"
            aria-label={`Export ${title} as PNG`}
            className="p-1.5 rounded-lg text-[#64748B] hover:text-[#2563EB] hover:bg-[#EFF6FF] transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
      <div ref={containerRef} className="w-full min-w-0 flex-1 min-h-[260px]">
        {children}
      </div>
    </Card>
  );
};

export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: 'primary' | 'secondary' | 'outline' | 'danger' | 'ghost';
    size?: 'sm' | 'md';
  }
> = ({ variant = 'primary', size = 'md', className = '', children, ...rest }) => {
  const variants = {
    primary: 'bg-[#2563EB] text-white hover:bg-[#1D4ED8] shadow-sm disabled:opacity-50',
    secondary: 'bg-[#102A56] text-white hover:bg-[#173A75] shadow-sm disabled:opacity-50',
    outline: 'bg-white border border-[#E5EAF3] text-[#14213D] hover:border-[#2563EB] hover:text-[#2563EB] disabled:opacity-50',
    danger: 'bg-[#DC2626] text-white hover:bg-red-700 disabled:opacity-50',
    ghost: 'text-[#64748B] hover:text-[#102A56] hover:bg-slate-100 disabled:opacity-50',
  };
  const sizes = {
    sm: 'px-3 py-1.5 text-xs rounded-lg',
    md: 'px-4 py-2 text-sm rounded-lg',
  };
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 font-medium transition-all ${variants[variant]} ${sizes[size]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
};

const STAGE_LABELS: Record<string, string> = {
  initializing_analytics: 'Initializing analytics',
  connecting_drive: 'Connecting to Google Drive',
  downloading_dataset: 'Downloading dataset',
  validating_csv: 'Validating CSV',
  profiling_columns: 'Profiling columns',
  preparing_analytics: 'Preparing analytics',
  loading_visualizations: 'Loading visualizations',
  dashboard_ready: 'Dashboard ready',
};

export const StartupSyncCard: React.FC<{
  status: DefaultDatasetStatus | undefined;
  backendError?: string | null;
  onRetry: () => void;
}> = ({ status, backendError, onRetry }) => {
  const isError = Boolean(backendError) || status?.status === 'error';
  const errorMessage = backendError || status?.error;
  const stages = status?.stages || Object.keys(STAGE_LABELS);
  const currentIdx = status?.stage_index ?? 0;

  return (
    <Card className="p-5 sm:p-8 max-w-2xl mx-auto my-6 sm:my-8">
      <div className="flex flex-col sm:flex-row items-start gap-4">
        <div
          className={`w-12 h-12 rounded-2xl flex items-center justify-center shrink-0 ${
            isError ? 'bg-red-50 text-[#DC2626]' : 'bg-[#EFF6FF] text-[#2563EB]'
          }`}
        >
          {isError ? (
            <AlertCircle className="w-6 h-6" />
          ) : (
            <Cloud className="w-6 h-6" />
          )}
        </div>
        <div className="flex-1 min-w-0 w-full">
          <h2 className="text-base sm:text-lg font-display font-bold text-[#102A56]">
            {backendError
              ? 'Unable to connect to the analytics backend.'
              : isError
              ? 'Dataset initialization failed. Please retry.'
              : 'Loading Flipkart Customer Service Dataset'}
          </h2>
          <p className="text-xs text-[#64748B] mt-1 leading-relaxed">
            {backendError
              ? 'Verify that the FastAPI backend is running on port 8001 (or VITE_API_BASE_URL is configured correctly) and click Retry.'
              : status?.message || 'Connecting to backend analytics service...'}
          </p>

          {!isError ? (
            <div className="mt-5 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {stages.map((st, idx) => {
                const done = idx < currentIdx || status?.stage === 'dashboard_ready';
                const active = idx === currentIdx && status?.stage !== 'dashboard_ready';
                return (
                  <div
                    key={st}
                    className={`flex items-center gap-2.5 px-3 py-2 rounded-lg border text-xs ${
                      done
                        ? 'bg-emerald-50/70 border-emerald-200 text-[#16A34A] font-medium'
                        : active
                        ? 'bg-[#EFF6FF] border-[#BFDBFE] text-[#2563EB] font-semibold'
                        : 'bg-[#F8FAFF] border-[#E5EAF3] text-[#64748B]'
                    }`}
                  >
                    {done ? (
                      <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                    ) : active ? (
                      <Loader2 className="w-3.5 h-3.5 shrink-0 animate-spin" />
                    ) : (
                      <span className="w-3.5 h-3.5 rounded-full border border-slate-300 shrink-0" />
                    )}
                    <span>{STAGE_LABELS[st] || st}</span>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              {errorMessage && errorMessage !== 'Unable to connect to the analytics backend.' && (
                <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-900 break-words">
                  {errorMessage}
                </div>
              )}
              <Button size="sm" onClick={onRetry}>
                <RefreshCw className="w-3.5 h-3.5" />
                Retry Google Drive Sync
              </Button>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
};
