import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { vi, describe, it, expect, beforeEach } from 'vitest';
import App from '../App';

const mockDefaultStatus = {
  status: 'ready',
  stage: 'dashboard_ready',
  stage_index: 7,
  stages: [
    'initializing_analytics',
    'connecting_drive',
    'downloading_dataset',
    'validating_csv',
    'profiling_columns',
    'preparing_analytics',
    'loading_visualizations',
    'dashboard_ready',
  ],
  message: 'Dashboard ready.',
  dataset_id: 'ds-1',
  source_type: 'google_drive',
  file_id: '1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg',
  source_url: 'https://drive.google.com/uc?export=download&id=1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg',
  filename: 'Customer_support_data.csv',
  row_count: 250,
  col_count: 6,
  checksum_sha256: 'abc123def456',
  cache_status: 'cached',
  stale: false,
  error: null,
  last_synced_at: '2026-01-01T00:00:00Z',
};

const mockDatasets = [
  {
    id: 'ds-1',
    name: 'Test Support Data',
    original_filename: 'support.csv',
    file_size_bytes: 20480,
    encoding: 'utf-8',
    delimiter: ',',
    row_count: 250,
    col_count: 6,
    cleaned_row_count: null,
    cleaned_col_count: null,
    has_cleaned_version: false,
    status: 'ready',
    is_default: true,
    cache_status: 'cached',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
];

const mockProfile = {
  dataset: mockDatasets[0],
  profile: {
    row_count: 250,
    col_count: 6,
    duplicate_row_count: 2,
    duplicate_row_pct: 0.8,
    missing_rows_count: 10,
    total_missing_cells: 12,
    completeness_pct: 99.2,
    quality_score: 96.5,
    type_groups: { numerical: ['CSAT Score', 'Item_price'], categorical: ['Channel Name'], datetime: [], text: [], identifier: [], constant: [] },
    constant_columns: [],
    pii_columns: [],
    total_outliers_iqr: 3,
    total_invalid_values: 0,
    columns: [
      {
        name: 'CSAT Score', raw_dtype: 'int64', inferred_dtype: 'numerical', missing_count: 0, missing_pct: 0,
        unique_count: 5, uniqueness_ratio: 0.02, is_constant: false, invalid_values_count: 0, invalid_reasons: [],
        outlier_iqr_count: 0, outlier_zscore_count: 0, sensitive_pii: false, pii_reason: '', numeric_summary: null,
        sample_values: ['5', '4'], top_values: [],
      },
      {
        name: 'Channel Name', raw_dtype: 'object', inferred_dtype: 'categorical', missing_count: 0, missing_pct: 0,
        unique_count: 3, uniqueness_ratio: 0.012, is_constant: false, invalid_values_count: 0, invalid_reasons: [],
        outlier_iqr_count: 0, outlier_zscore_count: 0, sensitive_pii: false, pii_reason: '', numeric_summary: null,
        sample_values: ['Inbound'], top_values: [],
      },
    ],
  },
  cleaned_profile: null,
  mappings: [
    { column_name: 'CSAT Score', semantic_role: 'target_csat', confidence: 'high', confirmed: true, inferred_dtype: 'numerical', rationale: 'Exact match' },
    { column_name: 'Channel Name', semantic_role: 'channel', confidence: 'high', confirmed: true, inferred_dtype: 'categorical', rationale: 'Exact match' },
  ],
  target_candidates: [],
};

const mockOverview = {
  empty: false,
  kpis: {
    total_interactions: 250,
    unique_customers: 210,
    unique_customer_source: 'Customer_id',
    unique_orders: 215,
    order_source_column: 'Order_id',
    csat: {
      available: true,
      column: 'CSAT Score',
      avg_csat: 4.12,
      median_csat: 4,
      satisfaction_rate_pct: 76.4,
      high_satisfaction_count: 191,
      high_satisfaction_pct: 76.4,
      low_satisfaction_count: 32,
      low_satisfaction_pct: 12.8,
      scale_info: { available: true, min: 1, max: 5, low_threshold: 2, high_threshold: 4, explanation: '1..5 scale' },
    },
    handling_time: { available: true, avg: 245.5, median: 220, p90: 410 },
    issue_response_time: { available: false },
    resolution_rate: { available: false },
    missing_rows: 10,
    missing_cells: 12,
    missing_rows_pct: 4.0,
  },
  charts: {
    csat_distribution: [{ score: '5', count: 140, pct: 56 }, { score: '1', count: 20, pct: 8 }],
    interactions_by_channel: [{ channel: 'Inbound', count: 150, pct: 60, avg_csat: 4.3 }],
    satisfaction_by_category: [{ category: 'Order Related', count: 100, avg_csat: 4.1 }],
    interaction_trends: [{ period: '2025-01-01', interactions: 50, avg_csat: 4.2 }],
    monthly_trends: [{ period: '2025-01', interactions: 250, avg_csat: 4.12 }],
    product_category_distribution: [{ product_category: 'Electronics', count: 90, avg_csat: 4.1 }],
    sentiment_distribution: [{ sentiment: 'Positive', count: 160, pct: 64 }],
    handling_time_distribution: [{ bin: '100-200', count: 80 }],
    agent_performance: [{ agent: 'Agent_A', label: 'Agent_A (n=40)', count: 40, avg_csat: 4.5 }],
    issue_response_performance: [],
  },
};

describe('Flipkart CSAT Intelligence Platform Frontend', () => {
  beforeEach(() => {
    localStorage.clear();
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      let payload: any = {};
      if (url.includes('/datasets/active')) {
        payload = { active_dataset_id: 'ds-1', dataset: mockDatasets[0], status: 'ready', initialization: mockDefaultStatus };
      } else if (url.includes('/datasets/default/status')) payload = mockDefaultStatus;
      else if (url.endsWith('/api/datasets')) payload = { datasets: mockDatasets };
      else if (url.includes('/profile')) payload = mockProfile;
      else if (url.includes('/filters')) payload = { date_columns: [], categorical_filters: [{ column: 'Channel Name', role: 'channel', label: 'Channel', options: [{ value: 'Inbound', count: 150 }] }], csat_range: { column: 'CSAT Score', min: 1, max: 5, unique_values: [1,2,3,4,5] } };
      else if (url.includes('/overview')) payload = mockOverview;
      else if (url.includes('/preview')) payload = { page: 1, total_pages: 1, total_rows: 250, columns: ['CSAT Score', 'Channel Name'], rows: [{ 'CSAT Score': 5, 'Channel Name': 'Inbound' }] };
      else if (url.includes('/models')) payload = { models: [] };
      else if (url.includes('/health')) payload = { status: 'ok', database_backend: 'sqlite', capabilities: { xgboost: true, shap: false, llm: { provider: 'none', configured: false } } };
      else if (url.includes('/settings')) payload = { max_upload_mb: 150, llm: { provider: 'none', configured: false } };

      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }) as any;
  });

  const renderAt = (route = '/') => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={[route]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>
    );
  };

  it('renders Executive Overview KPIs dynamically from API response', async () => {
    renderAt('/');
    await waitFor(() => {
      expect(screen.getByText('Executive Overview Dashboard')).toBeInTheDocument();
      expect(screen.getByText('4.12')).toBeInTheDocument();
      expect(screen.getAllByText('76.4%').length).toBeGreaterThanOrEqual(1);
      expect(screen.queryByText('Upload a Customer Service CSV to Begin')).not.toBeInTheDocument();
    });
  });

  it('displays startup initialization stages while Google Drive sync is running', async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/datasets/active')) {
        return new Response(
          JSON.stringify({
            active_dataset_id: null,
            dataset: null,
            status: 'initializing',
            initialization: {
              ...mockDefaultStatus,
              status: 'initializing',
              stage: 'downloading_dataset',
              stage_index: 2,
              dataset_id: null,
              message: 'Downloading dataset stream from Google Drive...',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.includes('/datasets/default/status')) {
        return new Response(
          JSON.stringify({
            ...mockDefaultStatus,
            status: 'initializing',
            stage: 'downloading_dataset',
            stage_index: 2,
            dataset_id: null,
            message: 'Downloading dataset stream from Google Drive...',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.endsWith('/api/datasets')) return new Response(JSON.stringify({ datasets: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      return new Response(JSON.stringify({}), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }) as any;

    renderAt('/');
    await waitFor(() => {
      expect(screen.getByText('Loading Flipkart Customer Service Dataset')).toBeInTheDocument();
      expect(screen.getByText('Downloading dataset stream from Google Drive...')).toBeInTheDocument();
    });
  });

  it('navigates across workspaces and enforces ML-trained guard on Prediction Studio', async () => {
    renderAt('/');

    await waitFor(() => expect(screen.getByText('Prediction Studio')).toBeInTheDocument());
    fireEvent.click(screen.getByText('Prediction Studio'));

    await waitFor(() => {
      expect(screen.getByText('Train a Compatible ML Model First')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Dataset Management'));
    await waitFor(() => {
      expect(screen.getByText('Dataset Management & Intelligence Engine')).toBeInTheDocument();
    });
  });

  it('opens global filter controls and allows filtering and reset', async () => {
    renderAt('/');
    await waitFor(() => expect(screen.getByText('Configure Filters')).toBeInTheDocument());
    fireEvent.click(screen.getByText('Configure Filters'));
    await waitFor(() => {
      expect(screen.getByPlaceholderText('Keyword filter...')).toBeInTheDocument();
    });
    fireEvent.change(screen.getByPlaceholderText('Keyword filter...'), { target: { value: 'refund' } });
    await waitFor(() => {
      expect(screen.getByText('1 active')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText('Reset'));
    await waitFor(() => {
      expect(screen.getByText('All records included')).toBeInTheDocument();
    });
  });

  it('recovers automatically from a stale dataset UUID 404 without staying stuck', async () => {
    let activeCalls = 0;
    const requestedOverviewIds: string[] = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/datasets/active')) {
        activeCalls += 1;
        const id = activeCalls === 1 ? 'a7ac1d4c-e0de-4d35-91a7-f3666673f93c' : 'ds-1';
        return new Response(
          JSON.stringify({
            active_dataset_id: id,
            dataset: { ...mockDatasets[0], id },
            status: 'ready',
            initialization: { ...mockDefaultStatus, dataset_id: id },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.includes('/datasets/default/status')) {
        return new Response(
          JSON.stringify({ ...mockDefaultStatus, dataset_id: activeCalls <= 1 ? 'a7ac1d4c-e0de-4d35-91a7-f3666673f93c' : 'ds-1' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.endsWith('/api/datasets')) {
        return new Response(JSON.stringify({ datasets: mockDatasets }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (url.includes('/overview')) {
        const m = url.match(/\/datasets\/([^/]+)\/overview/);
        if (m) requestedOverviewIds.push(m[1]);
        if (url.includes('a7ac1d4c-e0de-4d35-91a7-f3666673f93c')) {
          return new Response(
            JSON.stringify({ detail: "Dataset 'a7ac1d4c-e0de-4d35-91a7-f3666673f93c' not found." }),
            { status: 404, headers: { 'Content-Type': 'application/json' } }
          );
        }
        return new Response(JSON.stringify(mockOverview), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (url.includes('/profile')) {
        return new Response(JSON.stringify(mockProfile), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (url.includes('/filters')) {
        return new Response(JSON.stringify({ date_columns: [], categorical_filters: [], csat_range: null }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      return new Response(JSON.stringify({}), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }) as any;

    renderAt('/');
    await waitFor(() => {
      expect(screen.getByText('Executive Overview Dashboard')).toBeInTheDocument();
      expect(screen.getByText('4.12')).toBeInTheDocument();
    });
    expect(requestedOverviewIds).toContain('ds-1');
    expect(activeCalls).toBeGreaterThanOrEqual(2);
  });

  it('shows clear backend unreachable error instead of infinite loading', async () => {
    globalThis.fetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as any;

    renderAt('/');
    await waitFor(
      () => {
        expect(screen.getAllByText('Unable to connect to the analytics backend.').length).toBeGreaterThanOrEqual(1);
        expect(screen.getByText('Retry Google Drive Sync')).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });
});
