import React, { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { Cloud, Layers, Menu, RefreshCw } from 'lucide-react';
import { Sidebar } from './Sidebar';
import { GlobalFilterBar } from './GlobalFilterBar';
import { useWorkspace } from '../../context/WorkspaceContext';
import { Badge } from '../ui/Primitives';

const FILTER_ENABLED_PATHS = new Set(['/', '/eda', '/intelligence', '/insights']);

export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const location = useLocation();
  const {
    datasets,
    activeDatasetId,
    setActiveDatasetId,
    activeDetail,
    datasetVersion,
    setDatasetVersion,
    defaultStatus,
    refreshDefaultDataset,
    isSyncingDefault,
  } = useWorkspace();

  const showFilterBar = FILTER_ENABLED_PATHS.has(location.pathname);

  return (
    <div className="min-h-screen w-full overflow-x-clip flex items-stretch bg-[#F5F8FF] text-[#14213D]">
      <Sidebar
        mobileOpen={mobileOpen}
        onClose={() => setMobileOpen(false)}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
      />

      <div className="flex-1 flex flex-col min-w-0 w-full">
        {/* Top Enterprise Header */}
        <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-[#E5EAF3] px-3 sm:px-6 py-2.5 sm:py-3 flex flex-wrap items-center justify-between gap-2 sm:gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden min-h-[38px] min-w-[38px] flex items-center justify-center p-2 rounded-lg border border-[#E5EAF3] text-[#102A56] hover:bg-slate-50 shrink-0"
              aria-label="Open navigation menu"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="min-w-0">
              <div className="text-[11px] sm:text-xs font-medium text-[#64748B] truncate">
                <span className="sm:hidden font-display font-bold text-[#102A56]">Flipkart CSAT Intelligence</span>
                <span className="hidden sm:inline">
                  Machine Learning & Generative AI Customer Experience Intelligence
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto justify-end">
            {datasets.length > 0 && (
              <>
                <div className="flex items-center gap-1.5 min-w-0 flex-1 sm:flex-initial">
                  <span className="text-xs text-[#64748B] hidden md:inline shrink-0">Dataset:</span>
                  <select
                    value={activeDatasetId || ''}
                    onChange={(e) => setActiveDatasetId(e.target.value, true)}
                    aria-label="Select active dataset"
                    className="w-full sm:w-auto min-w-0 max-w-full sm:max-w-[220px] min-h-[36px] px-2.5 py-1.5 text-xs font-medium bg-[#F5F8FF] border border-[#E5EAF3] rounded-lg text-[#102A56] focus:outline-none focus:border-[#2563EB]"
                  >
                    {datasets.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.is_default ? '★ ' : ''}
                        {d.name} ({d.row_count.toLocaleString()} rows)
                      </option>
                    ))}
                  </select>
                </div>

                {activeDetail?.dataset.has_cleaned_version && (
                  <div className="inline-flex rounded-lg border border-[#E5EAF3] bg-[#F5F8FF] p-0.5 text-xs">
                    <button
                      type="button"
                      onClick={() => setDatasetVersion('original')}
                      className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                        datasetVersion === 'original'
                          ? 'bg-white text-[#102A56] shadow-sm'
                          : 'text-[#64748B] hover:text-[#102A56]'
                      }`}
                    >
                      Original
                    </button>
                    <button
                      type="button"
                      onClick={() => setDatasetVersion('cleaned')}
                      className={`px-2.5 py-1 rounded-md font-medium transition-colors flex items-center gap-1 ${
                        datasetVersion === 'cleaned'
                          ? 'bg-[#2563EB] text-white shadow-sm'
                          : 'text-[#64748B] hover:text-[#102A56]'
                      }`}
                    >
                      <Layers className="w-3 h-3" />
                      Cleaned
                    </button>
                  </div>
                )}

                {activeDetail && (
                  <Badge tone="neutral" className="hidden xl:inline-flex">
                    Quality {activeDetail.profile.quality_score}/100
                  </Badge>
                )}
              </>
            )}

            {defaultStatus && (
              <button
                type="button"
                onClick={() => refreshDefaultDataset()}
                disabled={isSyncingDefault}
                title={defaultStatus.message}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#EFF6FF] border border-[#BFDBFE] text-[#2563EB] text-xs font-semibold hover:bg-[#DBEAFE] transition-colors disabled:opacity-60"
              >
                {isSyncingDefault ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Cloud className="w-3.5 h-3.5" />
                )}
                <span>
                  {isSyncingDefault
                    ? 'Syncing Drive...'
                    : defaultStatus.stale
                    ? 'Cached (Stale)'
                    : 'Drive Synced'}
                </span>
              </button>
            )}
          </div>
        </header>

        {/* Main Workspace Canvas */}
        <main className="flex-1 px-3 sm:px-5 lg:px-6 py-4 sm:py-6 max-w-[1440px] w-full min-w-0 mx-auto">
          {showFilterBar && <GlobalFilterBar />}

          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.16, ease: 'easeOut' }}
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </div>
  );
};
