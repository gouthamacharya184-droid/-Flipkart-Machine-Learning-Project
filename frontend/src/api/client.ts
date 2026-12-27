import {
  ActiveDatasetResponse,
  AvailableFiltersResponse,
  CleaningHistoryResponse,
  ColumnMappingItem,
  DatasetDetailResponse,
  DatasetSummary,
  DefaultDatasetStatus,
  GlobalFilterParams,
  MLModelRun,
} from './types';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '')
  .trim()
  .replace(/\/+$/, '')
  .replace(/\/api$/, '');

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export const ACTIVE_DATASET_STORAGE_KEY = 'csat.activeDataset.v2';

function extractNotFoundPayload(data: any): { detail?: string; code?: string; active_dataset_id?: string } {
  if (!data || typeof data !== 'object') return {};
  if (data.detail && typeof data.detail === 'object') {
    return data.detail;
  }
  return data;
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 45000,
  retriedDatasetId = false
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  if (init?.signal) {
    init.signal.addEventListener('abort', () => controller.abort(), { once: true });
  }
  try {
    const resp = await fetch(apiUrl(path), { ...init, signal: controller.signal });
    const contentType = resp.headers.get('content-type') || '';
    if (!resp.ok) {
      let msg = `Request failed (${resp.status})`;
      if (contentType.includes('application/json')) {
        try {
          const data = await resp.json();
          const info = extractNotFoundPayload(data);
          // Single-step self-healing retry on structured DATASET_NOT_FOUND 404
          if (
            resp.status === 404 &&
            !retriedDatasetId &&
            info.code === 'DATASET_NOT_FOUND' &&
            info.active_dataset_id
          ) {
            const m = path.match(/\/api\/datasets\/([^/?#]+)/);
            const staleId = m?.[1];
            if (staleId && staleId !== info.active_dataset_id) {
              try {
                window.localStorage.setItem(ACTIVE_DATASET_STORAGE_KEY, info.active_dataset_id);
              } catch {
                // ignore storage errors
              }
              const nextPath = path.replace(
                `/api/datasets/${staleId}`,
                `/api/datasets/${info.active_dataset_id}`
              );
              return await requestJson<T>(nextPath, init, timeoutMs, true);
            }
          }
          if (info.detail) {
            msg = typeof info.detail === 'string' ? info.detail : JSON.stringify(info.detail);
          } else if (data?.detail) {
            msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
          }
        } catch {
          // ignore non-JSON body
        }
      } else if (contentType.includes('text/html')) {
        msg = `API endpoint ${path} returned HTML instead of JSON (HTTP ${resp.status}). Verify backend routing or VITE_API_BASE_URL.`;
      }
      throw new ApiError(msg, resp.status);
    }
    if (contentType.includes('text/html')) {
      throw new ApiError(
        `API endpoint ${path} returned HTML instead of JSON. Backend is not routed behind /api/* (check Vercel Root Directory or VITE_API_BASE_URL).`,
        502
      );
    }
    return (await resp.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if ((err as Error)?.name === 'AbortError') {
      throw new ApiError(`Request to ${path} timed out after ${Math.round(timeoutMs / 1000)}s.`, 408);
    }
    throw new ApiError('Unable to connect to the analytics backend.', 0);
  } finally {
    window.clearTimeout(timer);
  }
}

export function uploadCsvWithProgress(
  endpoint: string,
  file: File,
  datasetName: string | undefined,
  onProgress: (pct: number) => void
): Promise<DatasetDetailResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', apiUrl(endpoint), true);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) {
        onProgress(Math.round((ev.loaded / ev.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as DatasetDetailResponse);
        } catch {
          reject(new Error('Invalid JSON response from server.'));
        }
      } else {
        try {
          const err = JSON.parse(xhr.responseText);
          reject(new Error(err.detail || `Upload failed (${xhr.status})`));
        } catch {
          reject(new Error(`Upload failed (${xhr.status})`));
        }
      }
    };
    xhr.onerror = () => reject(new Error('Network error during CSV upload.'));

    const form = new FormData();
    form.append('file', file);
    if (datasetName && datasetName.trim()) {
      form.append('name', datasetName.trim());
    }
    xhr.send(form);
  });
}

export const api = {
  getHealth: () => requestJson<any>('/api/health', undefined, 10000),
  getSettings: () => requestJson<any>('/api/settings', undefined, 10000),
  updateLlmSettings: (payload: { provider: string; api_key?: string; model?: string }) =>
    requestJson<any>('/api/settings/llm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listDatasets: () => requestJson<{ datasets: DatasetSummary[] }>('/api/datasets', undefined, 15000),
  getActiveDataset: () => requestJson<ActiveDatasetResponse>('/api/datasets/active', undefined, 15000),
  getDefaultDatasetStatus: () => requestJson<DefaultDatasetStatus>('/api/datasets/default/status', undefined, 15000),
  getInitializationStatus: () => requestJson<any>('/api/system/initialization-status', undefined, 15000),
  refreshDefaultDataset: (sync = false) =>
    requestJson<DefaultDatasetStatus>(`/api/datasets/default/refresh?sync=${sync}`, { method: 'POST' }),
  restoreDefaultDataset: (sync = false) =>
    requestJson<DefaultDatasetStatus>(`/api/datasets/default/restore?sync=${sync}`, { method: 'POST' }),
  getDatasetProfile: (datasetId: string) =>
    requestJson<DatasetDetailResponse>(`/api/datasets/${datasetId}/profile`),
  updateMappings: (datasetId: string, mappings: ColumnMappingItem[]) =>
    requestJson<DatasetDetailResponse>(`/api/datasets/${datasetId}/mappings`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mappings }),
    }),
  previewDataset: (datasetId: string, page: number, pageSize: number, version: string, maskPii = true) =>
    requestJson<any>(
      `/api/datasets/${datasetId}/preview?page=${page}&page_size=${pageSize}&version=${version}&mask_pii=${maskPii}`
    ),
  deleteDataset: (datasetId: string) =>
    requestJson<any>(`/api/datasets/${datasetId}`, { method: 'DELETE' }),
  getAvailableFilters: (datasetId: string, version: string) =>
    requestJson<AvailableFiltersResponse>(`/api/datasets/${datasetId}/filters?version=${version}`),

  getFastOverview: (version = 'original') =>
    requestJson<any>(`/api/analytics/overview?version=${encodeURIComponent(version)}`, undefined, 30000),
  getOverview: (datasetId: string, filters: GlobalFilterParams) =>
    requestJson<any>(`/api/datasets/${datasetId}/overview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(filters),
    }),

  getEda: (datasetId: string, filters: GlobalFilterParams) =>
    requestJson<any>(`/api/datasets/${datasetId}/eda`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(filters),
    }),
  buildCustomChart: (datasetId: string, payload: any) =>
    requestJson<any>(`/api/datasets/${datasetId}/eda/chart`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getCleaningHistory: (datasetId: string) =>
    requestJson<CleaningHistoryResponse>(`/api/datasets/${datasetId}/clean`),
  previewCleaning: (datasetId: string, operation: string, params: Record<string, unknown>) =>
    requestJson<any>(`/api/datasets/${datasetId}/clean/preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ operation, params }),
    }),
  applyCleaning: (datasetId: string, operation: string, params: Record<string, unknown>) =>
    requestJson<CleaningHistoryResponse>(`/api/datasets/${datasetId}/clean`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ operation, params }),
    }),
  undoCleaning: (datasetId: string) =>
    requestJson<CleaningHistoryResponse>(`/api/datasets/${datasetId}/clean/undo`, { method: 'POST' }),
  resetCleaning: (datasetId: string) =>
    requestJson<CleaningHistoryResponse>(`/api/datasets/${datasetId}/clean/reset`, { method: 'POST' }),

  getSatisfactionAnalytics: (datasetId: string, filters: GlobalFilterParams, minAgentSamples: number) =>
    requestJson<any>(`/api/datasets/${datasetId}/analytics?min_agent_samples=${minAgentSamples}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(filters),
    }),

  inspectTarget: (datasetId: string, targetColumn: string, version: string) =>
    requestJson<any>(
      `/api/models/inspect-target?dataset_id=${encodeURIComponent(datasetId)}&target_column=${encodeURIComponent(targetColumn)}&dataset_version=${version}`
    ),
  scanLeakage: (datasetId: string, targetColumn: string, version: string) =>
    requestJson<any>(
      `/api/models/leakage-scan?dataset_id=${encodeURIComponent(datasetId)}&target_column=${encodeURIComponent(targetColumn)}&dataset_version=${version}`
    ),
  trainModels: (payload: any, asyncMode = true) =>
    requestJson<{ runs: MLModelRun[] }>(`/api/models/train?async_mode=${asyncMode}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listModels: (datasetId: string) =>
    requestJson<{ models: MLModelRun[] }>(`/api/models?dataset_id=${encodeURIComponent(datasetId)}`),
  evaluateModel: (modelId: string) => requestJson<MLModelRun>(`/api/models/${modelId}/evaluate`),
  selectChampionModel: (modelId: string, reason?: string) =>
    requestJson<MLModelRun>(`/api/models/${modelId}/select`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason }),
    }),
  deleteModel: (modelId: string) => requestJson<any>(`/api/models/${modelId}`, { method: 'DELETE' }),
  getModelSchema: (modelId: string) => requestJson<any>(`/api/models/${modelId}/schema`),
  predictSingle: (modelId: string, features: Record<string, unknown>) =>
    requestJson<any>(`/api/models/${modelId}/predict`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ features }),
    }),
  predictBatch: async (modelId: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return requestJson<any>(`/api/models/${modelId}/predict-batch`, { method: 'POST', body: form });
  },
  listPredictions: (datasetId: string) =>
    requestJson<any>(`/api/models/predictions?dataset_id=${encodeURIComponent(datasetId)}`),

  getInsights: (datasetId: string, filters: GlobalFilterParams, minAgentSamples: number) =>
    requestJson<any>(`/api/datasets/${datasetId}/insights?min_agent_samples=${minAgentSamples}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(filters),
    }),
  askInsights: (datasetId: string, question: string, filters: GlobalFilterParams, minAgentSamples: number) =>
    requestJson<any>(`/api/datasets/${datasetId}/insights/ask?min_agent_samples=${minAgentSamples}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, dataset_version: filters.dataset_version, filters }),
    }),

  listReports: (datasetId: string) =>
    requestJson<any>(`/api/reports?dataset_id=${encodeURIComponent(datasetId)}`),
  generateReport: (datasetId: string, payload: { dataset_version: string; model_id?: string | null; min_agent_samples: number }) =>
    requestJson<any>(`/api/reports/${datasetId}/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
};
