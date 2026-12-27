import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ACTIVE_DATASET_STORAGE_KEY, api } from '../api/client';
import {
  DatasetDetailResponse,
  DatasetSummary,
  DefaultDatasetStatus,
  GlobalFilterParams,
} from '../api/types';

interface WorkspaceContextValue {
  datasets: DatasetSummary[];
  loadingDatasets: boolean;
  refetchDatasets: () => void;
  defaultStatus: DefaultDatasetStatus | undefined;
  loadingDefaultStatus: boolean;
  isResolvingActive: boolean;
  backendError: string | null;
  refreshDefaultDataset: () => Promise<void>;
  restoreDefaultDataset: () => Promise<void>;
  recoverActiveDataset: () => Promise<string | null>;
  isSyncingDefault: boolean;
  activeDatasetId: string | null;
  setActiveDatasetId: (id: string | null, isManualSelect?: boolean) => void;
  activeDetail: DatasetDetailResponse | undefined;
  refetchDetail: () => void;
  datasetVersion: 'original' | 'cleaned';
  setDatasetVersion: (v: 'original' | 'cleaned') => void;
  filters: GlobalFilterParams;
  setFilters: React.Dispatch<React.SetStateAction<GlobalFilterParams>>;
  resetFilters: () => void;
  activeFilterCount: number;
  activeModelId: string | null;
  setActiveModelId: (id: string | null) => void;
  minAgentSamples: number;
  setMinAgentSamples: (n: number) => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined);

const emptyFilters = (version: 'original' | 'cleaned'): GlobalFilterParams => ({
  dataset_version: version,
  date_column: null,
  date_start: null,
  date_end: null,
  filters: {},
  csat_min: null,
  csat_max: null,
  search_text: null,
});

export const WorkspaceProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const queryClient = useQueryClient();
  const manualSelectionRef = useRef<boolean>(false);

  const [activeDatasetId, setActiveDatasetIdState] = useState<string | null>(null);
  const [datasetVersion, setDatasetVersionState] = useState<'original' | 'cleaned'>('original');
  const [filters, setFilters] = useState<GlobalFilterParams>(() => emptyFilters('original'));
  const [activeModelId, setActiveModelId] = useState<string | null>(null);
  const [minAgentSamples, setMinAgentSamples] = useState<number>(20);

  // Authoritative backend active dataset resolution (source of truth)
  const pollStartRef = useRef<number>(Date.now());
  const {
    data: activeRes,
    isLoading: loadingActive,
    error: activeError,
    refetch: refetchActive,
  } = useQuery({
    queryKey: ['active-dataset'],
    queryFn: api.getActiveDataset,
    staleTime: 0,
    retry: 1,
    refetchInterval: (query) => {
      if (query.state.status === 'error') return false;
      const st = query.state.data?.status;
      if (st !== 'idle' && st !== 'initializing') return false;
      if (Date.now() - pollStartRef.current > 90000) return false;
      return 1500;
    },
  });

  // Poll default Google Drive dataset initialization status idempotently
  const {
    data: defaultStatusData,
    isLoading: loadingDefaultStatus,
    error: statusError,
    refetch: refetchDefaultStatus,
  } = useQuery({
    queryKey: ['default-dataset-status'],
    queryFn: api.getDefaultDatasetStatus,
    retry: 1,
    refetchInterval: (query) => {
      if (query.state.status === 'error') return false;
      const st = query.state.data?.status;
      if (st !== 'idle' && st !== 'initializing') return false;
      if (Date.now() - pollStartRef.current > 90000) return false;
      return 1500;
    },
  });

  const defaultStatus = defaultStatusData ?? activeRes?.initialization;
  const backendError =
    !activeDatasetId && !activeRes?.active_dataset_id
      ? ((activeError as Error | null)?.message || (statusError as Error | null)?.message || null)
      : null;

  const { data: listData, isLoading: loadingDatasets, refetch: refetchDatasets } = useQuery({
    queryKey: ['datasets'],
    queryFn: api.listDatasets,
    staleTime: 60000,
  });

  const datasets = listData?.datasets ?? [];

  // Synchronize dataset list and active resolution when initialization finishes
  const prevStatusRef = useRef<string | undefined>(undefined);
  useEffect(() => {
    const st = defaultStatus?.status;
    if (st && st !== prevStatusRef.current) {
      prevStatusRef.current = st;
      if (st === 'ready' || st === 'degraded') {
        refetchActive();
        refetchDatasets();
        if (defaultStatus?.dataset_id) {
          queryClient.invalidateQueries({ queryKey: ['dataset-profile', defaultStatus.dataset_id] });
          queryClient.invalidateQueries({ queryKey: ['overview', defaultStatus.dataset_id] });
          queryClient.invalidateQueries({ queryKey: ['eda', defaultStatus.dataset_id] });
          queryClient.invalidateQueries({ queryKey: ['csat-intelligence', defaultStatus.dataset_id] });
        }
      }
    }
  }, [defaultStatus?.status, defaultStatus?.dataset_id, refetchActive, refetchDatasets, queryClient]);

  // Keep activeDatasetId strictly synchronized with backend-confirmed dataset records
  useEffect(() => {
    const backendActiveId = activeRes?.active_dataset_id ?? defaultStatus?.dataset_id ?? null;

    // Preserve explicit manual selection ONLY if it still exists in the registered dataset list
    if (manualSelectionRef.current && activeDatasetId) {
      if (loadingDatasets || datasets.some((d) => d.id === activeDatasetId)) {
        return;
      }
      // Manual selection was deleted or became stale; fall back to backend active
      manualSelectionRef.current = false;
    }

    if (backendActiveId) {
      // Wait if datasets have already loaded and confirm backendActiveId is valid
      if (!loadingDatasets && datasets.length > 0 && !datasets.some((d) => d.id === backendActiveId)) {
        const validFallback = datasets.find((d) => d.is_default) || datasets[0];
        if (validFallback && activeDatasetId !== validFallback.id) {
          setActiveDatasetIdState(validFallback.id);
          setDatasetVersionState('original');
          setFilters(emptyFilters('original'));
          setActiveModelId(null);
        }
        return;
      }
      if (activeDatasetId !== backendActiveId) {
        setActiveDatasetIdState(backendActiveId);
        try {
          window.localStorage.setItem(ACTIVE_DATASET_STORAGE_KEY, backendActiveId);
        } catch {
          // ignore storage errors
        }
        setDatasetVersionState('original');
        setFilters(emptyFilters('original'));
        setActiveModelId(null);
      }
      return;
    }

    if (!loadingActive && !loadingDatasets) {
      const defaultFromList = datasets.find((d) => d.is_default) || datasets[0];
      if (defaultFromList && activeDatasetId !== defaultFromList.id) {
        setActiveDatasetIdState(defaultFromList.id);
      } else if (!datasets.length && activeDatasetId) {
        setActiveDatasetIdState(null);
      }
    }
  }, [activeRes?.active_dataset_id, defaultStatus?.dataset_id, datasets, activeDatasetId, loadingActive, loadingDatasets]);

  // Recover from a stale/deleted UUID by re-resolving the authoritative backend active dataset
  const recoverActiveDataset = useCallback(async (): Promise<string | null> => {
    pollStartRef.current = Date.now();
    manualSelectionRef.current = false;
    await queryClient.cancelQueries({ queryKey: ['overview'] });
    await queryClient.cancelQueries({ queryKey: ['eda'] });
    await queryClient.cancelQueries({ queryKey: ['csat-intelligence'] });
    await queryClient.cancelQueries({ queryKey: ['dataset-profile'] });

    const [freshActive] = await Promise.all([
      api.getActiveDataset().catch(() => null),
      refetchDatasets(),
      refetchDefaultStatus(),
    ]);

    const resolvedId = freshActive?.active_dataset_id ?? null;
    if (freshActive) {
      queryClient.setQueryData(['active-dataset'], freshActive);
    }

    if (resolvedId) {
      setActiveDatasetIdState(resolvedId);
      setDatasetVersionState('original');
      setFilters(emptyFilters('original'));
      setActiveModelId(null);
      queryClient.invalidateQueries({ queryKey: ['overview', resolvedId] });
      queryClient.invalidateQueries({ queryKey: ['dataset-profile', resolvedId] });
      return resolvedId;
    }

    // No valid active dataset exists yet — trigger default Drive initialization
    await api.restoreDefaultDataset(false).catch(() => null);
    await refetchDefaultStatus();
    await refetchActive();
    return null;
  }, [queryClient, refetchActive, refetchDatasets, refetchDefaultStatus]);

  const { data: activeDetail, refetch: refetchDetail } = useQuery({
    queryKey: ['dataset-profile', activeDatasetId],
    queryFn: () => api.getDatasetProfile(activeDatasetId!),
    enabled: Boolean(activeDatasetId),
    staleTime: 60000,
    retry: (failureCount, err) => {
      const status = (err as { status?: number })?.status;
      if (status === 404) return false;
      return failureCount < 1;
    },
  });

  useEffect(() => {
    if (activeDetail && !activeDetail.dataset.has_cleaned_version && datasetVersion === 'cleaned') {
      setDatasetVersionState('original');
      setFilters((prev) => ({ ...prev, dataset_version: 'original' }));
    }
  }, [activeDetail, datasetVersion]);

  const setActiveDatasetId = (id: string | null, isManualSelect = true) => {
    manualSelectionRef.current = Boolean(id && isManualSelect);
    setActiveDatasetIdState(id);
    setDatasetVersionState('original');
    setFilters(emptyFilters('original'));
    setActiveModelId(null);
  };

  const refreshMut = useMutation({
    mutationFn: () => api.refreshDefaultDataset(false),
    onSuccess: async () => {
      await refetchDefaultStatus();
      await refetchActive();
    },
  });

  const restoreMut = useMutation({
    mutationFn: () => api.restoreDefaultDataset(false),
    onSuccess: async (res) => {
      manualSelectionRef.current = false;
      await refetchDefaultStatus();
      await refetchActive();
      await refetchDatasets();
      if (res.dataset_id) {
        setActiveDatasetIdState(res.dataset_id);
        setDatasetVersionState('original');
        setFilters(emptyFilters('original'));
        setActiveModelId(null);
      }
    },
  });

  const refreshDefaultDataset = async () => {
    await refreshMut.mutateAsync();
  };

  const restoreDefaultDataset = async () => {
    await restoreMut.mutateAsync();
  };

  const setDatasetVersion = (v: 'original' | 'cleaned') => {
    setDatasetVersionState(v);
    setFilters((prev) => ({ ...prev, dataset_version: v }));
  };

  const resetFilters = () => {
    setFilters(emptyFilters(datasetVersion));
  };

  const activeFilterCount = useMemo(() => {
    let count = 0;
    if (filters.date_start || filters.date_end) count += 1;
    if (filters.csat_min !== null || filters.csat_max !== null) count += 1;
    if (filters.search_text && filters.search_text.trim()) count += 1;
    for (const arr of Object.values(filters.filters)) {
      if (arr && arr.length > 0) count += 1;
    }
    return count;
  }, [filters]);

  const isResolvingActive = loadingActive && !activeDatasetId;

  const isSyncingDefault =
    defaultStatus?.status === 'initializing' ||
    refreshMut.isPending ||
    restoreMut.isPending;

  return (
    <WorkspaceContext.Provider
      value={{
        datasets,
        loadingDatasets,
        refetchDatasets,
        defaultStatus,
        loadingDefaultStatus,
        isResolvingActive,
        backendError,
        refreshDefaultDataset,
        restoreDefaultDataset,
        recoverActiveDataset,
        isSyncingDefault,
        activeDatasetId,
        setActiveDatasetId,
        activeDetail,
        refetchDetail,
        datasetVersion,
        setDatasetVersion,
        filters,
        setFilters,
        resetFilters,
        activeFilterCount,
        activeModelId,
        setActiveModelId,
        minAgentSamples,
        setMinAgentSamples,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
};

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error('useWorkspace must be used inside WorkspaceProvider');
  return ctx;
}
