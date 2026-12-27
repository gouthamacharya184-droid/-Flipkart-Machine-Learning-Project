import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Filter, RotateCcw, Search, ChevronDown, ChevronUp, X } from 'lucide-react';
import { api } from '../../api/client';
import { useWorkspace } from '../../context/WorkspaceContext';
import { Badge, Button, Card } from '../ui/Primitives';

export const GlobalFilterBar: React.FC = () => {
  const { activeDatasetId, datasetVersion, filters, setFilters, resetFilters, activeFilterCount } =
    useWorkspace();
  const [expanded, setExpanded] = useState(false);

  const { data: avail } = useQuery({
    queryKey: ['dataset-filters', activeDatasetId, datasetVersion],
    queryFn: () => api.getAvailableFilters(activeDatasetId!, datasetVersion),
    enabled: Boolean(activeDatasetId),
  });

  if (!activeDatasetId || !avail) return null;

  const hasDateCols = avail.date_columns.length > 0;
  const selectedDateCol = filters.date_column || avail.date_columns[0]?.column || '';

  const toggleCatValue = (col: string, val: string) => {
    setFilters((prev) => {
      const current = prev.filters[col] || [];
      const exists = current.includes(val);
      const nextArr = exists ? current.filter((v) => v !== val) : [...current, val];
      const nextMap = { ...prev.filters };
      if (nextArr.length === 0) delete nextMap[col];
      else nextMap[col] = nextArr;
      return { ...prev, filters: nextMap };
    });
  };

  return (
    <Card className="mb-5 overflow-hidden">
      <div className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 bg-white">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setExpanded((e) => !e)}
            className="inline-flex items-center gap-2 text-xs font-semibold text-[#102A56] hover:text-[#2563EB] transition-colors"
          >
            <Filter className="w-3.5 h-3.5 text-[#2563EB]" />
            <span>Global Synchronized Filters</span>
            {expanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>

          {activeFilterCount > 0 ? (
            <Badge tone="blue">{activeFilterCount} active</Badge>
          ) : (
            <span className="text-xs text-[#64748B]">All records included</span>
          )}

          {/* Active Filter Chips */}
          {(filters.date_start || filters.date_end) && (
            <Badge tone="navy" className="gap-1.5">
              Date: {filters.date_start || '...'} → {filters.date_end || '...'}
              <button
                type="button"
                onClick={() => setFilters((p) => ({ ...p, date_start: null, date_end: null }))}
                aria-label="Clear date filter"
              >
                <X className="w-3 h-3" />
              </button>
            </Badge>
          )}
          {(filters.csat_min !== null || filters.csat_max !== null) && (
            <Badge tone="navy" className="gap-1.5">
              Target: {filters.csat_min ?? 'min'}–{filters.csat_max ?? 'max'}
              <button
                type="button"
                onClick={() => setFilters((p) => ({ ...p, csat_min: null, csat_max: null }))}
                aria-label="Clear target range"
              >
                <X className="w-3 h-3" />
              </button>
            </Badge>
          )}
          {Object.entries(filters.filters).map(([col, vals]) =>
            vals.map((val) => (
              <Badge key={`${col}:${val}`} tone="blue" className="gap-1.5">
                {col}: {val}
                <button
                  type="button"
                  onClick={() => toggleCatValue(col, val)}
                  aria-label={`Remove ${col} filter ${val}`}
                >
                  <X className="w-3 h-3" />
                </button>
              </Badge>
            ))
          )}
        </div>

        <div className="flex items-center gap-2">
          {activeFilterCount > 0 && (
            <Button variant="ghost" size="sm" onClick={resetFilters}>
              <RotateCcw className="w-3.5 h-3.5" />
              Reset
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={() => setExpanded((e) => !e)}>
            {expanded ? 'Hide Controls' : 'Configure Filters'}
          </Button>
        </div>
      </div>

      {expanded && (
        <div className="px-4 py-4 border-t border-[#E5EAF3] bg-[#F8FAFF] space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            {hasDateCols && (
              <>
                <div>
                  <label className="block text-[11px] font-semibold text-[#64748B] mb-1">
                    Date Column
                  </label>
                  <select
                    value={selectedDateCol}
                    onChange={(e) => setFilters((p) => ({ ...p, date_column: e.target.value }))}
                    className="w-full px-2.5 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                  >
                    {avail.date_columns.map((dc) => (
                      <option key={dc.column} value={dc.column}>
                        {dc.column} ({dc.min_date} to {dc.max_date})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[11px] font-semibold text-[#64748B] mb-1">Start Date</label>
                    <input
                      type="date"
                      value={filters.date_start || ''}
                      onChange={(e) =>
                        setFilters((p) => ({
                          ...p,
                          date_column: selectedDateCol || null,
                          date_start: e.target.value || null,
                        }))
                      }
                      className="w-full px-2 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-[#64748B] mb-1">End Date</label>
                    <input
                      type="date"
                      value={filters.date_end || ''}
                      onChange={(e) =>
                        setFilters((p) => ({
                          ...p,
                          date_column: selectedDateCol || null,
                          date_end: e.target.value || null,
                        }))
                      }
                      className="w-full px-2 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                    />
                  </div>
                </div>
              </>
            )}

            {avail.csat_range && (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[11px] font-semibold text-[#64748B] mb-1">
                    Min {avail.csat_range.column}
                  </label>
                  <input
                    type="number"
                    step="any"
                    placeholder={String(avail.csat_range.min)}
                    value={filters.csat_min ?? ''}
                    onChange={(e) =>
                      setFilters((p) => ({
                        ...p,
                        csat_min: e.target.value === '' ? null : Number(e.target.value),
                      }))
                    }
                    className="w-full px-2.5 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#64748B] mb-1">
                    Max {avail.csat_range.column}
                  </label>
                  <input
                    type="number"
                    step="any"
                    placeholder={String(avail.csat_range.max)}
                    value={filters.csat_max ?? ''}
                    onChange={(e) =>
                      setFilters((p) => ({
                        ...p,
                        csat_max: e.target.value === '' ? null : Number(e.target.value),
                      }))
                    }
                    className="w-full px-2.5 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-[11px] font-semibold text-[#64748B] mb-1">
                Search Text / Remarks
              </label>
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#64748B] absolute left-2.5 top-2" />
                <input
                  type="text"
                  placeholder="Keyword filter..."
                  value={filters.search_text || ''}
                  onChange={(e) => setFilters((p) => ({ ...p, search_text: e.target.value || null }))}
                  className="w-full pl-8 pr-2.5 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                />
              </div>
            </div>
          </div>

          {avail.categorical_filters.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-2 border-t border-[#E5EAF3]">
              {avail.categorical_filters.slice(0, 8).map((cf) => {
                const selected = filters.filters[cf.column] || [];
                return (
                  <div key={cf.column}>
                    <label className="block text-[11px] font-semibold text-[#64748B] mb-1 truncate">
                      {cf.label}
                    </label>
                    <select
                      value=""
                      onChange={(e) => {
                        if (e.target.value) toggleCatValue(cf.column, e.target.value);
                      }}
                      className="w-full px-2.5 py-1.5 text-xs bg-white border border-[#E5EAF3] rounded-lg focus:outline-none focus:border-[#2563EB]"
                    >
                      <option value="">
                        {selected.length > 0 ? `${selected.length} selected (add/toggle)...` : 'All values'}
                      </option>
                      {cf.options.slice(0, 40).map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {selected.includes(opt.value) ? '✓ ' : ''}
                          {opt.value} ({opt.count.toLocaleString()})
                        </option>
                      ))}
                    </select>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </Card>
  );
};
