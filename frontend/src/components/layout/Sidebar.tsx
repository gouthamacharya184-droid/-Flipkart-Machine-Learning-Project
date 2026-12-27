import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  BrainCircuit,
  ChevronLeft,
  ChevronRight,
  Database,
  FileText,
  FlaskConical,
  LayoutDashboard,
  Settings,
  Sparkles,
  Wand2,
  X,
} from 'lucide-react';
import { useWorkspace } from '../../context/WorkspaceContext';

export const NAV_ITEMS = [
  { to: '/', label: 'Overview Dashboard', icon: LayoutDashboard },
  { to: '/datasets', label: 'Dataset Management', icon: Database },
  { to: '/eda', label: 'Exploratory Data Analysis', icon: BarChart3 },
  { to: '/cleaning', label: 'Data Quality & Cleaning', icon: Wand2 },
  { to: '/intelligence', label: 'CSAT Intelligence', icon: Activity },
  { to: '/ml-lab', label: 'ML Laboratory', icon: FlaskConical },
  { to: '/prediction', label: 'Prediction Studio', icon: BrainCircuit },
  { to: '/insights', label: 'AI Business Insights', icon: Sparkles },
  { to: '/reports', label: 'Reports & Exports', icon: FileText },
  { to: '/settings', label: 'Settings & Info', icon: Settings },
];

export const Sidebar: React.FC<{
  mobileOpen: boolean;
  onClose: () => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
}> = ({ mobileOpen, onClose, collapsed = false, onToggleCollapse }) => {
  const { activeDetail } = useWorkspace();

  const renderContent = (isMobile: boolean) => {
    const isMini = !isMobile && collapsed;
    return (
      <div
        className={`flex flex-col h-full overflow-hidden bg-white border-r border-[#E5EAF3] select-none transition-[width] duration-200 ${
          isMini ? 'w-[72px]' : 'w-64'
        }`}
      >
        {/* Brand header */}
        <div className="shrink-0 px-4 py-4 border-b border-[#E5EAF3] flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-9 h-9 shrink-0 rounded-xl bg-[#102A56] text-white flex items-center justify-center font-display font-bold text-sm shadow-sm">
              FK
            </div>
            {!isMini && (
              <div className="min-w-0">
                <div className="font-display font-bold text-sm text-[#102A56] leading-tight truncate">
                  CSAT Intelligence
                </div>
                <div className="text-[11px] text-[#64748B] truncate">Flipkart CX Platform</div>
              </div>
            )}
          </div>
          {isMobile ? (
            <button
              type="button"
              onClick={onClose}
              className="p-2 rounded-lg text-[#64748B] hover:bg-slate-100"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
          ) : (
            onToggleCollapse && (
              <button
                type="button"
                onClick={onToggleCollapse}
                className="p-1.5 rounded-lg text-[#64748B] hover:text-[#102A56] hover:bg-slate-100 transition-colors"
                aria-label={isMini ? 'Expand sidebar' : 'Collapse sidebar'}
                title={isMini ? 'Expand sidebar' : 'Collapse sidebar'}
              >
                {isMini ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
              </button>
            )
          )}
        </div>

        {/* Navigation items */}
        <nav className="flex-1 min-h-0 overflow-y-auto px-2.5 py-4 space-y-1" aria-label="Main navigation">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={onClose}
              title={isMini ? label : undefined}
              className={({ isActive }) =>
                `flex items-center ${
                  isMini ? 'justify-center px-2' : 'gap-3 px-3'
                } py-2.5 min-h-[40px] rounded-lg text-[13px] font-medium transition-all ${
                  isActive
                    ? 'bg-[#EFF6FF] text-[#2563EB] font-semibold shadow-sm border border-[#DBEAFE]'
                    : 'text-[#64748B] hover:text-[#102A56] hover:bg-slate-50 border border-transparent'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              {!isMini && <span className="truncate">{label}</span>}
            </NavLink>
          ))}
        </nav>

        {/* Active Dataset Summary Footer */}
        {!isMini && (
          <div className="shrink-0 mt-auto p-3.5 m-3 rounded-xl bg-[#F5F8FF] border border-[#E5EAF3]">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
              Active Dataset
            </div>
            {activeDetail ? (
              <div className="mt-1">
                <div className="text-xs font-semibold text-[#102A56] truncate">
                  {activeDetail.dataset.name}
                </div>
                <div className="text-[11px] text-[#64748B] mt-0.5 tabular-nums">
                  {activeDetail.dataset.row_count.toLocaleString()} rows • {activeDetail.dataset.col_count} cols
                </div>
              </div>
            ) : (
              <div className="text-xs text-[#64748B] mt-1">Resolving default dataset…</div>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <>
      <aside className="hidden lg:block shrink-0 sticky top-0 h-screen overflow-hidden bg-white">{renderContent(false)}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div className="fixed inset-0 bg-[#102A56]/35 backdrop-blur-[1px]" onClick={onClose} />
          <div className="relative z-10 h-full max-w-[85vw]">{renderContent(true)}</div>
        </div>
      )}
    </>
  );
};
